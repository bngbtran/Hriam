#!/usr/bin/env python3
"""Dựng bộ dữ liệu giọng nói Ê Đê từ video bản tin YouTube: audio tiếng Ê Đê, phụ đề tiếng Việt in cứng trên hình.

    python scripts/speech_dataset.py download   # tải video + audio theo config/videos.yaml
    python scripts/speech_dataset.py region     # tự dò vùng phụ đề, lưu ảnh xem trước để kiểm tra
    python scripts/speech_dataset.py ocr        # đọc phụ đề theo thời gian, ra các đoạn (cue) có mốc giờ
    python scripts/speech_dataset.py segment    # cắt audio Ê Đê theo cue, ra clip wav 16 kHz mono
    python scripts/speech_dataset.py report     # khử trùng, chia nhóm, thống kê, ra manifest
    python scripts/speech_dataset.py all        # chạy lần lượt cả 5 bước

Thêm --video ID để chỉ chạy một video. Bước nào đã có kết quả thì bỏ qua, thêm --force để làm lại.

Vào:  config/videos.yaml (chỉ tải video có permission: true)
Tạm:  data/raw/speech/videos/<id>/  video, audio, info.json, region.json
      data/interim/speech/<id>/      audio16k.wav, cues.jsonl, segments.jsonl, preview_*.png
Ra:   data/speech/clips/<id>/*.wav, data/speech/manifest.jsonl, data/speech/stats.json

Mỗi dòng manifest là một clip: audio tiếng Ê Đê, câu tiếng Việt (OCR từ phụ đề), trường "ede" để trống chờ
chép lời. "status" cho biết clip dùng được ("ok") hay bị loại vì sao; "group" là một khối liền mạch trong
video (dùng để chia train/test theo khối, tránh rò rỉ).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "speech"
VIDEOS = RAW / "videos"
INTERIM = ROOT / "data" / "interim" / "speech"
OUT = ROOT / "data" / "speech"
SR = 16000
SENTENCE_END = (".", "?", "!", "…", ":", ";")


# ---------------------------------------------------------------- tiện ích chung

def short(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")


def clean_text(text: str) -> str:
    """Chuẩn hoá chữ OCR: NFC, gộp khoảng trắng, bỏ ký tự rác ở hai đầu."""
    text = unicodedata.normalize("NFC", re.sub(r"\s+", " ", text or "")).strip()
    return text.strip("|_~`^*#=<>[]{}\\/ ")


def norm_key(text: str) -> str:
    """Khoá so sánh: chữ thường, bỏ dấu câu. Giữ dấu thanh vì tiếng Việt cần."""
    text = unicodedata.normalize("NFC", text.lower())
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, norm_key(a), norm_key(b)).ratio()


def ffmpeg_exe() -> str:
    import imageio_ffmpeg  # noqa: PLC0415 - có sẵn file ffmpeg, không cần cài riêng
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe(path: Path) -> dict:
    """Thời lượng và kích thước khung hình, đọc từ thông tin ffmpeg in ra (không cần ffprobe)."""
    err = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stderr
    info: dict = {"duration": None, "width": None, "height": None}
    if m := re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", err):
        info["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    if m := re.search(r"Video: .*?, (\d{2,5})x(\d{2,5})", err):
        info["width"], info["height"] = int(m[1]), int(m[2])
    return info


def find_media(folder: Path, kind: str) -> Path | None:
    return next((p for p in sorted(folder.glob(f"{kind}.*"))
                 if p.suffix not in {".part", ".json", ".ytdl", ".temp"}), None)


def video_ids(only: str | None) -> list[str]:
    if only:
        return [only]
    return sorted(p.name for p in VIDEOS.iterdir() if p.is_dir()) if VIDEOS.exists() else []


# ---------------------------------------------------------------- 1. tải video

def read_videos(path: Path) -> tuple[list[dict], list[dict]]:
    """Đọc config/videos.yaml, trả (mục được phép, mục bị chặn). Chỉ đúng giá trị true mới là được phép."""
    import yaml  # noqa: PLC0415
    items = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("videos") or [] if path.exists() else []
    return ([v for v in items if v.get("permission") is True], [v for v in items if v.get("permission") is not True])


def rights(video: dict) -> dict:
    """Quyền sử dụng ghi kèm mỗi video và mỗi clip. consent là phép dùng giọng để train, mặc định là không."""
    return {"license": video.get("license"), "permission_evidence": video.get("evidence"),
            "consent": video.get("voice_consent") is True}


def cmd_download(args) -> None:
    import yt_dlp  # noqa: PLC0415

    allowed, blocked = read_videos(args.sources)
    for video in blocked:
        print(f"  CẢNH BÁO: bỏ qua {video.get('url')}, chưa có permission: true trong {short(args.sources)}",
              file=sys.stderr)
    if not allowed:
        sys.exit(f"Không có video nào được phép trong {short(args.sources)}.")
    common = {"quiet": True, "no_warnings": True, "ignoreerrors": True, "noprogress": True}
    entries, skipped = [], 0
    with yt_dlp.YoutubeDL({**common, "extract_flat": "in_playlist"}) as ydl:
        for video in allowed:
            url, skip = video["url"], set(video.get("exclude") or [])
            info = ydl.extract_info(url, download=False)
            if not info:
                print(f"  Bỏ qua, không đọc được: {url}")
                continue
            found = [e for e in (info.get("entries") or [info]) if e and e.get("id")]
            entries += [{**e, "rights": rights(video)} for e in found if e["id"] not in skip]
            skipped += sum(e["id"] in skip for e in found)
    print(f"Tìm thấy {len(entries)} video" + (f", bỏ qua {skipped} video theo exclude." if skipped else "."))

    h = args.max_height
    formats = {"video": f"bv*[height<={h}][vcodec^=avc1]/bv*[height<={h}]/b[height<={h}]",
               "audio": "ba[ext=m4a]/ba/b"}
    for entry in {e["id"]: e for e in entries}.values():
        vid = entry["id"]
        folder = VIDEOS / vid
        if (folder / "info.json").exists() and find_media(folder, "video") and find_media(folder, "audio"):
            info = json.loads((folder / "info.json").read_text(encoding="utf-8")) | {"rights": entry["rights"]}
            (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  {vid}: đã có, chỉ cập nhật quyền sử dụng")
            continue
        folder.mkdir(parents=True, exist_ok=True)
        url = entry.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}"
        meta = None
        for kind, fmt in formats.items():
            if find_media(folder, kind):
                continue
            with yt_dlp.YoutubeDL({**common, "format": fmt, "outtmpl": str(folder / f"{kind}.%(ext)s")}) as ydl:
                meta = ydl.extract_info(url, download=True) or meta
        if not (meta and find_media(folder, "video") and find_media(folder, "audio")):
            print(f"  {vid}: tải lỗi, chạy lại lệnh để thử tiếp")
            continue
        keep = ("id", "title", "channel", "uploader", "upload_date", "duration", "webpage_url", "license")
        (folder / "info.json").write_text(json.dumps({k: meta.get(k) for k in keep} | {"rights": entry["rights"]},
                                                     ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {vid}: {meta.get('title')} ({(meta.get('duration') or 0) / 60:.1f} phút)")


# ---------------------------------------------------------------- 2. vùng phụ đề

@dataclass
class Region:
    """Vùng phụ đề theo tỉ lệ khung hình (0–1)."""
    y0: float
    y1: float
    x0: float = 0.0
    x1: float = 1.0

    def pixels(self, width: int, height: int) -> tuple[int, int, int, int]:
        """(x, y, rộng, cao) theo pixel, làm tròn số chẵn cho ffmpeg."""
        x, y = int(self.x0 * width) // 2 * 2, int(self.y0 * height) // 2 * 2
        w = max(2, (int(self.x1 * width) - x) // 2 * 2)
        h = max(2, (int(self.y1 * height) - y) // 2 * 2)
        return x, y, w, h

    @classmethod
    def parse(cls, text: str) -> Region:
        parts = [float(v) for v in text.split(",")]
        if len(parts) not in (2, 4) or not all(0 <= v <= 1 for v in parts):
            raise argparse.ArgumentTypeError("--region cần dạng y0,y1 hoặc y0,y1,x0,x1, giá trị từ 0 đến 1")
        return cls(*parts)


def pick_band(frames_boxes: list[list[tuple]], min_conf: float = 0.3, bin_size: float = 0.02) -> Region | None:
    """Chọn dải ngang chứa phụ đề từ các hộp chữ OCR của nhiều khung hình.

    Mỗi hộp là (y0, y1, x0, x1, text, conf) theo tỉ lệ khung hình. Phụ đề thay đổi theo thời gian, còn logo
    hay tên kênh thì đứng yên, nên dải được chọn là dải có NHIỀU CÂU KHÁC NHAU nhất, không phải dải có chữ
    xuất hiện nhiều nhất.
    """
    valid = [b for boxes in frames_boxes for b in boxes if len(b[4].strip()) >= 3 and b[5] >= min_conf]
    texts: dict[int, set] = defaultdict(set)
    for b in valid:
        texts[int((b[0] + b[1]) / 2 / bin_size)].add(norm_key(b[4]))
    if not texts:
        return None
    best = max(texts, key=lambda k: (len(texts[k]), k))
    if len(texts[best]) < 2:
        return None
    center = (best + 0.5) * bin_size
    sel = [b for b in valid if abs((b[0] + b[1]) / 2 - center) <= 0.06]
    y0, y1 = max(0.0, min(b[0] for b in sel) - 0.02), min(1.0, max(b[1] for b in sel) + 0.02)
    x0, x1 = max(0.0, min(b[2] for b in sel) - 0.03), min(1.0, max(b[3] for b in sel) + 0.03)
    # câu dài ngắn khác nhau: giữ tối thiểu khoảng 15%–85% chiều ngang
    return Region(round(y0, 3), round(y1, 3), round(min(x0, 0.15), 3), round(max(x1, 0.85), 3))


def grab_frame(video: Path, t: float) -> np.ndarray | None:
    import cv2  # noqa: PLC0415
    out = subprocess.run([ffmpeg_exe(), "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    return cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR) if out else None


def ocr_reader():
    import easyocr  # noqa: PLC0415
    return easyocr.Reader(["vi"], gpu=False, verbose=False)


def frame_boxes(reader, frame: np.ndarray) -> list[tuple]:
    """Hộp chữ ở nửa dưới khung hình, toạ độ theo tỉ lệ khung hình."""
    import cv2  # noqa: PLC0415
    h, w = frame.shape[:2]
    top = h // 2
    scale = min(1.0, 960 / w)
    small = cv2.resize(frame[top:], None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    boxes = []
    for box, text, conf in reader.readtext(small):
        xs, ys = [p[0] / scale for p in box], [p[1] / scale for p in box]
        boxes.append(((top + min(ys)) / h, (top + max(ys)) / h, min(xs) / w, max(xs) / w, text, float(conf)))
    return boxes


def load_region(vid: str) -> Region | None:
    path = VIDEOS / vid / "region.json"
    return Region(**json.loads(path.read_text(encoding="utf-8"))) if path.exists() else None


def detect_region(vid: str, reader, given: Region | None, samples: int, force: bool) -> Region | None:
    import cv2  # noqa: PLC0415
    video = find_media(VIDEOS / vid, "video")
    if not video:
        print(f"  {vid}: chưa có video, chạy bước download trước")
        return None
    if not (given or force) and (region := load_region(vid)):
        return region
    duration = probe(video)["duration"] or 0
    times = [duration * (0.05 + 0.9 * i / max(1, samples - 1)) for i in range(samples)]
    frames = [(t, f) for t in times if (f := grab_frame(video, t)) is not None]
    region = given or pick_band([frame_boxes(reader, f) for _, f in frames])
    if not region:
        print(f"  {vid}: không dò được vùng phụ đề, hãy chỉ định bằng --region y0,y1")
        return None
    (VIDEOS / vid / "region.json").write_text(json.dumps(asdict(region)), encoding="utf-8")
    folder = INTERIM / vid
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("preview_*.png"):
        old.unlink()
    for i, (t, frame) in enumerate(frames[1::max(1, len(frames) // 3)][:3]):
        h, w = frame.shape[:2]
        x, y, rw, rh = region.pixels(w, h)
        cv2.rectangle(frame, (x, y), (x + rw, y + rh), (0, 0, 255), 3)
        cv2.imwrite(str(folder / f"preview_{i}_{int(t)}s.png"), frame)
    print(f"  {vid}: vùng phụ đề y={region.y0}–{region.y1}, x={region.x0}–{region.x1}; "
          f"xem ảnh kiểm tra ở {short(folder)}/preview_*.png")
    return region


def cmd_region(args) -> None:
    reader = None if args.region else ocr_reader()
    for vid in video_ids(args.video):
        detect_region(vid, reader, args.region, args.samples, force=True)


# ---------------------------------------------------------------- 3. OCR phụ đề theo thời gian

@dataclass
class Cue:
    start: float
    end: float
    text: str
    conf: float
    frame: str | None = None  # ảnh khung hình đại diện, để người duyệt đối chiếu
    lines: list[str] | None = None  # chữ theo từng dòng
    new: str = ""  # các dòng mới hiện ra so với trạng thái trước


def text_mask(gray: np.ndarray, bright: int, width: int = 160, mode: str = "bright") -> np.ndarray:
    """Mặt nạ chữ trên bản thu nhỏ của vùng chữ.

    mode="bright": điểm sáng hơn ngưỡng, hợp với phụ đề chữ trắng/vàng đè lên video.
    mode="contrast": điểm khác hẳn màu nền (trung vị), hợp với chữ màu trên nền phẳng như slide bài giảng.
    """
    import cv2  # noqa: PLC0415
    h = max(8, round(gray.shape[0] * width / gray.shape[1]))
    small = cv2.resize(gray, (width, h), interpolation=cv2.INTER_AREA)
    if mode == "contrast":
        return np.abs(small.astype(np.int16) - int(np.median(small))) > 40
    return small >= bright


def mask_change(a: np.ndarray, b: np.ndarray) -> float:
    """Mức khác nhau giữa hai mặt nạ: 0 là giống hệt, 1 là khác hoàn toàn."""
    union = np.logical_or(a, b).sum()
    return float(np.logical_xor(a, b).sum() / union) if union else 0.0


def is_change(mask: np.ndarray, prev: np.ndarray, change: float = 0.35, min_area: float = 0.005) -> bool:
    """Đổi trạng thái khi mặt nạ khác nhiều theo tỉ lệ (đổi câu phụ đề), hoặc khi phần khác đủ lớn so với cả
    khung (slide hiện thêm một dòng). Con trỏ chuột hay nhiễu nhỏ không đạt cả hai ngưỡng."""
    rel = mask_change(mask, prev)
    return rel > change or (rel >= 0.05 and np.logical_xor(mask, prev).mean() >= min_area)


def added_box(mask: np.ndarray, prev: np.ndarray | None, pad: int = 2) -> tuple[float, float, float, float]:
    """Vùng có nét chữ MỚI so với trạng thái trước, theo tỉ lệ (y0, y1, x0, x1). Không có gì mới thì cả khung."""
    added = mask if prev is None else np.logical_and(mask, np.logical_not(prev))
    if added.mean() < 0.001:
        return (0.0, 1.0, 0.0, 1.0)
    rows, cols = np.flatnonzero(added.any(axis=1)), np.flatnonzero(added.any(axis=0))
    h, w = mask.shape
    return (max(0, rows[0] - pad) / h, min(h, rows[-1] + 1 + pad) / h,
            max(0, cols[0] - pad) / w, min(w, cols[-1] + 1 + pad) / w)


def find_states(frames, fps: float, bright: int = 200, change: float = 0.35, min_ink: float = 0.004,
                min_dur: float = 0.3, mode: str = "bright") -> list[tuple[float, float, np.ndarray, tuple]]:
    """Gom các khung liên tiếp có cùng chữ thành (bắt đầu, kết thúc, khung đại diện, vùng chữ mới).

    Khung đại diện là khung có nhiều nét chữ nhất (từ khung thứ 2 trở đi, tránh lúc chữ đang hiện dần).
    Vùng chữ mới so với trạng thái trước: với phụ đề là cả dải phụ đề, với slide hiện từng dòng là dòng vừa
    hiện. Trạng thái gần như không có nét chữ (không có phụ đề) bị bỏ.
    """
    states, cur, prev = [], None, None
    step = 1 / fps
    for t, gray in frames:
        mask = text_mask(gray, bright, mode=mode)
        ink = float(mask.mean())
        if cur is None or is_change(mask, prev, change):
            if cur:
                states.append(cur)
            cur = {"start": t, "end": t + step, "n": 1, "frame": gray, "ink": ink, "mask": mask}
        else:
            cur["end"] = t + step
            cur["n"] += 1
            if cur["n"] == 2 or ink > cur["ink"]:
                cur["frame"], cur["ink"], cur["mask"] = gray, max(ink, cur["ink"]), mask
        prev = mask
    if cur:
        states.append(cur)
    out = []
    for i, s in enumerate(states):
        if s["ink"] >= min_ink and s["end"] - s["start"] >= min_dur:
            out.append((s["start"], s["end"], s["frame"], added_box(s["mask"], states[i - 1]["mask"] if i else None)))
    return out


def crop_box(gray: np.ndarray, box: tuple[float, float, float, float], pad: int = 6) -> np.ndarray:
    h, w = gray.shape
    y0, y1 = max(0, int(box[0] * h) - pad), min(h, int(box[1] * h) + pad)
    x0, x1 = max(0, int(box[2] * w) - pad), min(w, int(box[3] * w) + pad)
    return gray[y0:y1, x0:x1]


def group_lines(results: list) -> list[str]:
    """Gom các hộp chữ OCR thành dòng: hộp có tâm dọc gần nhau (dưới nửa chiều cao hộp) là cùng một dòng."""
    items = sorted(((sum(p[1] for p in box) / 4, max(p[1] for p in box) - min(p[1] for p in box),
                     min(p[0] for p in box), text) for box, text, _ in results), key=lambda r: r[0])
    lines: list[list] = []
    for yc, h, x, text in items:
        if lines and abs(yc - lines[-1][0]) < max(4.0, 0.5 * max(h, lines[-1][1])):
            lines[-1][2].append((x, text))
        else:
            lines.append([yc, h, [(x, text)]])
    return [t for _, _, parts in lines if (t := clean_text(" ".join(s for _, s in sorted(parts))))]


def read_text(reader, gray: np.ndarray) -> tuple[str, float, list[str]]:
    """OCR một khung: trả chữ ghép (trên xuống, trái sang phải), độ tin cậy trung bình, và từng dòng."""
    results = reader.readtext(gray)
    if not results:
        return "", 0.0, []
    lines = group_lines(results)
    weight = sum(len(r[1]) for r in results) or 1
    return " ".join(lines), round(sum(float(r[2]) * len(r[1]) for r in results) / weight, 3), lines


def new_lines(lines: list[str], previous: list[str], sim: float = 0.8) -> list[str]:
    """Các dòng mới hiện ra so với trạng thái trước. Slide bài giảng hiện từng dòng khi giáo viên đọc, nên
    dòng mới chính là nội dung đang được đọc trong đoạn audio đó."""
    return [line for line in lines if not any(similar(line, p) >= sim for p in previous)]


# ---------------------------------------------------------------- tách cặp Ê Đê – Việt, sửa chữ Ê Đê

VI_TONES = {"̀", "́", "̉", "̣"}  # huyền, sắc, hỏi, nặng: tiếng Ê Đê không dùng


def token_lang(token: str) -> str:
    """'vi' nếu có dấu thanh tiếng Việt; 'ede' nếu có dấu chỉ tiếng Ê Đê dùng (trăng trên e/i/o/u/ê/ô/ơ/ư,
    móc trên c, ƀ, ñ); '' nếu không rõ (ví dụ 'con', 'ăn', 'mâo' viết giống nhau ở cả hai)."""
    nfd = unicodedata.normalize("NFD", token.lower())
    if any(c in VI_TONES for c in nfd):
        return "vi"
    if "ƀ" in nfd or "ñ" in unicodedata.normalize("NFC", token.lower()) or "̌" in nfd:
        return "ede"
    for i, c in enumerate(nfd):
        if c == "̆" and i and nfd[i - 1] != "a":  # ă có ở cả hai; ĕ ĭ ŏ ŭ, ê̆ ô̆ ơ̆ ư̆ chỉ Ê Đê có
            return "ede"
    return ""


def split_pair(line: str) -> tuple[str, str]:
    """Tách một dòng slide thành (Ê Đê, Việt). Có dấu ':' thì tách theo dấu đó. Không thì tìm chỗ bắt đầu
    phần tiếng Việt: sau từ Ê Đê cuối cùng, ưu tiên ngay sau dấu câu, rồi đến từ viết hoa, rồi đến từ có dấu thanh."""
    line = re.sub(r"^\s*(?:[-–•·*+]|\d{1,2}\s*[.)])\s*", "", clean_text(line))
    if ":" in line:
        ede, vi = line.split(":", 1)
        return ede.strip(" -"), vi.strip(" -")
    tokens = line.split()
    langs = [token_lang(t) for t in tokens]
    candidates = []
    # Ê Đê trước, Việt sau: "Si anăn ih? Bạn tên gì?"
    last_ede = max((i for i, lang in enumerate(langs) if lang == "ede"), default=-1)
    first_vi = next((i for i in range(last_ede + 1, len(tokens)) if langs[i] == "vi"), None)
    if first_vi is not None:
        cut = next((j + 1 for j in range(last_ede + 1, first_vi) if tokens[j][-1] in "?.!,"), None)
        if cut is None:  # từ viết hoa gần nhất trước từ tiếng Việt đầu tiên: "Hjan bhbŭk | Mưa bụi"
            cut = next((j for j in range(first_vi, last_ede, -1) if tokens[j][:1].isupper()), first_vi)
        candidates.append((tokens[:cut], tokens[cut:]))
    # Việt trước, Ê Đê sau, phần Ê Đê mở đầu bằng chữ hoa: "Con kiến Hdăm"
    last_vi = max((i for i, lang in enumerate(langs) if lang == "vi"), default=-1)
    if (0 <= last_vi < len(tokens) - 1 and "vi" not in langs[last_vi + 1:]
            and tokens[last_vi + 1][:1].isupper()):
        candidates.append((tokens[last_vi + 1:], tokens[:last_vi + 1]))
    candidates = [(e, v) for e, v in candidates if e and v]
    if not candidates:
        return (line, "") if "vi" not in langs else ("", line)

    def score(c):
        ede_marks = sum(token_lang(t) == "ede" for t in c[0])
        # trong phần tiếng Việt, từ viết hoa giữa câu mà không có dấu thanh thường là từ Ê Đê bị kéo nhầm sang
        stray = sum(1 for t in c[1][1:] if t[:1].isupper() and token_lang(t) != "vi")
        return (ede_marks, -stray)

    ede, vi = max(candidates, key=score)  # hoà điểm thì giữ thứ tự Ê Đê trước
    return " ".join(ede), " ".join(vi)


def base_key(word: str) -> str:
    """Bỏ hết dấu: 'kĕč' -> 'kec', 'ƀăng' -> 'bang'."""
    nfd = unicodedata.normalize("NFD", word.lower().replace("đ", "d").replace("ƀ", "b"))
    return "".join(c for c in nfd if not unicodedata.combining(c))


def _marks_as_breve(word: str) -> str:
    """Chữ Ê Đê không có dấu thanh: dấu thanh hay dấu ngã mà OCR đọc ra thường là dấu trăng bị đọc sai."""
    nfd = unicodedata.normalize("NFD", word)
    return "".join("̆" if c in VI_TONES or (c == "̃" and i and nfd[i - 1] != "n") else c
                   for i, c in enumerate(nfd))


def lost_vowel(word: str) -> bool:
    """Từ chỉ có phụ âm: OCR đã làm rụng nguyên âm ("mŏ hĕ" -> "m hĕ"). Không tự điền: ngữ cảnh hay chọn sai."""
    letters = [c for c in unicodedata.normalize("NFD", word.lower()) if c.isalpha()]
    return bool(letters) and not set(letters) & set("aeiouy")


class EdeVocab:
    """Kho từ Ê Đê (Kinh Thánh + từ điển) để sửa chữ OCR: tìm từ trong kho có cùng chữ khi bỏ dấu, chọn từ
    có dấu giống nhất (rồi đến từ hay gặp hơn). Từ đã có trong kho thì giữ nguyên."""
    PUNCT = ".,?!:;\"'()[]“”‘’…-–"

    def __init__(self, counts: Counter):
        self.counts = counts
        self.by_base: dict[str, list[str]] = defaultdict(list)
        for word in counts:
            self.by_base[base_key(word)].append(word)

    @classmethod
    def load(cls, folder: Path = ROOT / "data" / "dataset") -> EdeVocab:
        counts: Counter = Counter()
        for path in folder.glob("*.jsonl"):
            for row in read_jsonl(path):
                counts.update(w.strip(cls.PUNCT) for w in unicodedata.normalize("NFC", row.get("ede", "")).lower().split())
        counts.pop("", None)
        return cls(counts)

    def fix_word(self, token: str) -> str:
        core = token.strip(self.PUNCT)
        if not core or core.lower() in self.counts or not (cands := self.by_base.get(base_key(core))):
            return token
        probe_nfd = _marks_as_breve(core.lower())
        # OCR thường chỉ mất hoặc đọc sai một dấu: không nhận từ cần thêm từ 2 dấu trở lên ("con" -> "čôñ")
        probe_marks = Counter(c for c in probe_nfd if unicodedata.combining(c))
        cands = [w for w in cands if sum((Counter(c for c in unicodedata.normalize("NFD", w)
                                                  if unicodedata.combining(c)) - probe_marks).values()) <= 1]
        if not cands:
            return token
        best = max(cands, key=lambda w: (SequenceMatcher(None, probe_nfd, unicodedata.normalize("NFD", w)).ratio(),
                                         self.counts[w]))
        if core[0].isupper():
            best = best[0].upper() + best[1:]
        return token.replace(core, best, 1)

    def fix(self, text: str) -> str:
        return " ".join(self.fix_word(t) for t in text.split())


def merge_cues(cues: list[Cue], sim: float = 0.8, gap: float = 0.5) -> list[Cue]:
    """Gộp các cue liền nhau có cùng câu (do nền video sáng làm mặt nạ nhảy), giữ bản OCR tin cậy nhất."""
    out: list[Cue] = []
    for cue in cues:
        if not cue.text:
            continue
        last = out[-1] if out else None
        if last and cue.start - last.end <= gap and similar(cue.text, last.text) >= sim:
            last.end = cue.end
            if cue.conf > last.conf:
                last.text, last.conf, last.frame, last.lines = cue.text, cue.conf, cue.frame, cue.lines
        else:
            out.append(Cue(cue.start, cue.end, cue.text, cue.conf, cue.frame, cue.lines))
    return out


def mark_new(cues: list[Cue], max_gap: float = 2.0) -> list[Cue]:
    """Điền cue.new: dòng mới so với cue liền trước (cách nhau quá max_gap giây thì coi là slide mới)."""
    for i, cue in enumerate(cues):
        prev = cues[i - 1] if i and cue.start - cues[i - 1].end <= max_gap else None
        lines = cue.lines if cue.lines is not None else [cue.text]
        cue.new = " / ".join(new_lines(lines, (prev.lines or [prev.text]) if prev else []))
    return cues


def iter_crops(video: Path, region: Region, fps: float):
    """Đọc vùng phụ đề (ảnh xám) theo nhịp fps bằng ffmpeg, không giải mã cả khung vào Python."""
    meta = probe(video)
    x, y, w, h = region.pixels(meta["width"], meta["height"])
    cmd = [ffmpeg_exe(), "-v", "error", "-i", str(video), "-vf", f"fps={fps},crop={w}:{h}:{x}:{y}",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size, i = w * h, 0
    try:
        while len(buf := proc.stdout.read(size)) == size:
            yield i / fps, np.frombuffer(buf, np.uint8).reshape(h, w)
            i += 1
    finally:
        proc.stdout.close()
        proc.wait()


def ocr_video(vid: str, reader, args) -> list[Cue] | None:
    out_path = INTERIM / vid / "cues.jsonl"
    if out_path.exists() and not args.force:
        return [Cue(**c) for c in read_jsonl(out_path)]
    region = detect_region(vid, reader, None, args.samples, force=False)
    if not region:
        return None
    video = find_media(VIDEOS / vid, "video")
    states = find_states(iter_crops(video, region, args.fps), args.fps, bright=args.bright, mode=args.mask)
    print(f"  {vid}: {len(states)} lần đổi phụ đề, đang OCR...")
    import cv2  # noqa: PLC0415
    frame_dir = INTERIM / vid / "frames"
    frame_dir.mkdir(parents=True, exist_ok=True)
    for old in frame_dir.glob("*.png"):
        old.unlink()
    raw = []
    for i, (s, e, frame, box) in enumerate(states):
        path = frame_dir / f"state_{i:04d}.png"
        h, w = frame.shape
        shown = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        cv2.rectangle(shown, (int(box[2] * w), int(box[0] * h)), (int(box[3] * w), int(box[1] * h)), (0, 0, 255), 2)
        cv2.imwrite(str(path), shown)
        # chỉ OCR vùng chữ mới hiện: đúng nội dung đang được đọc, và nhanh hơn OCR cả khung
        text, conf, lines = read_text(reader, crop_box(frame, box))
        raw.append(Cue(round(s, 2), round(e, 2), text, conf, short(path).replace("\\", "/"), lines))
    cues = mark_new(merge_cues(raw))
    keep = {c.frame for c in cues}
    for path in frame_dir.glob("*.png"):
        if short(path).replace("\\", "/") not in keep:
            path.unlink()
    write_jsonl(out_path, [asdict(c) for c in cues])
    print(f"  {vid}: {len(cues)} câu phụ đề -> {short(out_path)}")
    return cues


def cmd_ocr(args) -> None:
    reader = ocr_reader()
    for vid in video_ids(args.video):
        ocr_video(vid, reader, args)


# ---------------------------------------------------------------- 4. cắt audio

def join_utterances(cues: list[Cue], max_gap: float = 0.35, max_dur: float = 15.0) -> list[Cue]:
    """Nối các cue là nửa câu (chưa có dấu kết câu, cách nhau rất ngắn) thành một câu, không quá max_dur giây."""
    out: list[Cue] = []
    for cue in cues:
        last = out[-1] if out else None
        if (last and not last.text.endswith(SENTENCE_END) and cue.start - last.end <= max_gap
                and cue.end - last.start <= max_dur):
            last.text = f"{last.text} {cue.text}"
            last.end = cue.end
            last.conf = min(last.conf, cue.conf)
            last.new = " / ".join(p for p in (last.new, cue.new) if p)
        else:
            out.append(Cue(cue.start, cue.end, cue.text, cue.conf, cue.frame, cue.lines, cue.new))
    return out


def frame_energy(audio: np.ndarray, hop: int = 160) -> np.ndarray:
    """Năng lượng RMS theo từng khung 10 ms."""
    n = len(audio) // hop
    frames = audio[: n * hop].astype(np.float32).reshape(n, hop)
    return np.sqrt((frames ** 2).mean(axis=1) + 1e-9)


def refine(energy: np.ndarray, t: float, window: float = 0.25, hop_s: float = 0.01) -> float:
    """Dời mốc cắt về chỗ im lặng trong ±window giây, để không cắt giữa âm tiết.

    Trong các điểm gần im lặng nhất (không quá 1,2 lần mức thấp nhất), chọn điểm gần mốc gốc nhất: mốc đã nằm
    trong khoảng lặng thì gần như giữ nguyên.
    """
    lo, hi = max(0, int((t - window) / hop_s)), min(len(energy), int((t + window) / hop_s) + 1)
    if hi <= lo:
        return max(0.0, t)
    window_energy = energy[lo:hi]
    quiet = np.flatnonzero(window_energy <= window_energy.min() * 1.2)
    best = quiet[np.argmin(np.abs(lo + quiet - t / hop_s))]
    return round((lo + int(best)) * hop_s, 2)


def split_by_silence(energy: np.ndarray, start: float, end: float, threshold: float, min_gap: float = 0.4,
                     min_len: float = 0.3, pad: float = 0.1, hop_s: float = 0.01) -> list[tuple[float, float]]:
    """Tách một đoạn dài thành các lần nói: các tiếng cách nhau dưới min_gap giây được gộp làm một."""
    lo, hi = int(start / hop_s), min(len(energy), int(end / hop_s))
    voiced = energy[lo:hi] > threshold
    runs, run_start = [], None
    for i, v in enumerate(voiced):
        if v and run_start is None:
            run_start = i
        elif not v and run_start is not None:
            runs.append([run_start, i])
            run_start = None
    if run_start is not None:
        runs.append([run_start, len(voiced)])
    merged: list[list[int]] = []
    for run in runs:
        if merged and (run[0] - merged[-1][1]) * hop_s < min_gap:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    return [(round(max(start, (lo + a) * hop_s - pad), 2), round(min(end, (lo + b) * hop_s + pad), 2))
            for a, b in merged if (b - a) * hop_s >= min_len]


def plan_segments(cues: list[Cue], energy: np.ndarray, total: float, pad: float = 0.1,
                  max_dur: float = 15.0) -> list[tuple[float, float, Cue, bool]]:
    """Mốc cắt cho từng câu: nới ra một chút rồi dời về chỗ im lặng; câu sau không chồng lên câu trước.

    Câu dài hơn max_dur (ví dụ cả một slide bài giảng) được tách theo khoảng lặng. Phần tử thứ 4 cho biết
    chữ có khớp đúng clip không: clip tách ra chỉ là một phần của câu, cần người nghe và chép lời lại.
    """
    threshold = float(np.percentile(energy, 20)) * 2 if len(energy) else 0.0
    plans, prev_end = [], 0.0
    for cue in cues:
        start = max(prev_end, refine(energy, cue.start - pad))
        end = min(total, refine(energy, cue.end + pad))
        if end - start <= 0.2:
            continue
        if end - start <= max_dur:
            plans.append((start, end, cue, True))
        else:
            plans += [(s, e, cue, False) for s, e in split_by_silence(energy, start, end, threshold)]
        prev_end = end
    return plans


def extract_audio(vid: str, force: bool) -> Path | None:
    src = find_media(VIDEOS / vid, "audio")
    if not src:
        print(f"  {vid}: chưa có audio, chạy bước download trước")
        return None
    out = INTERIM / vid / "audio16k.wav"
    if not out.exists() or force:
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-i", str(src), "-ac", "1", "-ar", str(SR),
                        "-c:a", "pcm_s16le", str(out)], check=True)
    return out


def pair_fields(new_text: str, vocab: EdeVocab | None) -> dict:
    """Gợi ý lời Ê Đê và nghĩa tiếng Việt từ các dòng mới trên hình (mỗi dòng một cặp, nối bằng ' / ')."""
    pairs = [split_pair(line) for line in new_text.split(" / ") if line.strip()] if new_text else []
    ede = [vocab.fix(e) if vocab else e for e, _ in pairs if e]
    return {"ede_ocr": " / ".join(ede), "vi_ocr": " / ".join(v for _, v in pairs if v)}


def segment_video(vid: str, args, vocab: EdeVocab | None = None) -> list[dict] | None:
    import soundfile as sf  # noqa: PLC0415
    seg_path = INTERIM / vid / "segments.jsonl"
    if seg_path.exists() and not args.force:
        return read_jsonl(seg_path)
    cues = [Cue(**c) for c in read_jsonl(INTERIM / vid / "cues.jsonl")]
    if not cues:
        print(f"  {vid}: chưa có cues, chạy bước ocr trước")
        return None
    if not any(c.new for c in cues):  # cues từ bản script cũ chưa có trường này
        cues = mark_new(cues)
    wav = extract_audio(vid, args.force)
    if not wav:
        return None
    audio, sr = sf.read(wav, dtype="int16")
    energy = frame_energy(audio)
    clip_dir = OUT / "clips" / vid
    clip_dir.mkdir(parents=True, exist_ok=True)
    for old in clip_dir.glob("*.wav"):
        old.unlink()
    rows = []
    plans = plan_segments(join_utterances(cues, max_dur=args.max_dur), energy, len(audio) / sr,
                          max_dur=args.max_dur)
    for i, (start, end, cue, aligned) in enumerate(plans):
        clip_id = f"{vid}_{i:04d}"
        path = clip_dir / f"{clip_id}.wav"
        sf.write(path, audio[int(start * sr): int(end * sr)], sr, subtype="PCM_16")
        rows.append({"id": clip_id, "video_id": vid, "start": start, "end": end, "duration": round(end - start, 2),
                     "audio": short(path).replace("\\", "/"), "ocr_text": cue.text, "new_text": cue.new,
                     **pair_fields(cue.new, vocab), "ocr_conf": cue.conf, "aligned": aligned, "frame": cue.frame,
                     "ede": None, "vi": None})
    write_jsonl(seg_path, rows)
    print(f"  {vid}: {len(rows)} clip -> {short(clip_dir)}")
    return rows


def cmd_segment(args) -> None:
    vocab = EdeVocab.load()
    for vid in video_ids(args.video):
        segment_video(vid, args, vocab)


# ---------------------------------------------------------------- 5. khử trùng, chia nhóm, thống kê

def envelope(path: Path, points: int = 64) -> np.ndarray:
    """Đường bao năng lượng rút gọn của một clip: dấu vân tay rẻ để nhận ra cùng một bản ghi âm."""
    import soundfile as sf  # noqa: PLC0415
    audio, _ = sf.read(path, dtype="int16")
    energy = frame_energy(audio)
    if len(energy) < 2:
        return np.zeros(points)
    return np.interp(np.linspace(0, len(energy) - 1, points), np.arange(len(energy)), energy)


def same_recording(a: dict, b: dict, fingerprint) -> bool:
    """Cùng câu chữ chưa chắc cùng bản ghi (có thể đọc lại). Coi là trùng khi thời lượng gần bằng nhau và
    đường bao năng lượng tương quan cao."""
    if abs(a["duration"] - b["duration"]) > 0.25:
        return False
    fa, fb = fingerprint(a), fingerprint(b)
    if fa.std() == 0 or fb.std() == 0:
        return False
    return float(np.corrcoef(fa, fb)[0, 1]) >= 0.9


def label_rows(rows: list[dict], fingerprint, min_conf: float = 0.5, min_dur: float = 1.0, max_dur: float = 20.0,
               group_gap: float = 8.0) -> list[dict]:
    """Gắn status, dup_of, group cho từng clip. Thứ tự rows: theo video rồi theo thời gian."""
    by_text: dict[str, list[dict]] = defaultdict(list)
    prev: dict | None = None
    group = -1
    for row in rows:
        if not prev or prev["video_id"] != row["video_id"] or row["start"] - prev["end"] > group_gap:
            group += 1
        row["group"] = f"{row['video_id']}-g{group:03d}"
        prev = row
        row["dup_of"] = None
        if row["duration"] < min_dur:
            row["status"] = "too_short"
        elif row["duration"] > max_dur:
            row["status"] = "too_long"
        elif row["ocr_conf"] < min_conf:
            row["status"] = "low_conf"  # khung hình không đọc được chữ: thường là đoạn mở đầu, chuyển cảnh
        elif not row.get("aligned", True):
            row["status"] = "needs_transcript"  # clip là một phần của câu dài: chữ OCR chỉ là ngữ cảnh
        elif len(norm_key(row["ocr_text"]).split()) < 2:
            row["status"] = "low_conf"
        else:
            key = norm_key(row.get("new_text") or row["ocr_text"])
            twin = next((o for o in by_text[key] if same_recording(row, o, fingerprint)), None)
            if twin:
                row["status"], row["dup_of"] = "duplicate", twin["id"]
            else:
                row["status"] = "ok"
                by_text[key].append(row)
    return rows


REVIEW_STATUSES = ("ok", "needs_transcript", "low_conf")


def write_review(rows: list[dict], path: Path) -> None:
    """Bảng cho người bản ngữ: nghe clip, xem ảnh, sửa cột ede (đúng lời Ê Đê nghe được) và vi (nghĩa).

    Cột ede, vi điền sẵn gợi ý máy đọc từ dòng chữ mới hiện trên hình (ede đã sửa theo kho từ); new_text là
    chữ OCR gốc của dòng mới, ocr_text là toàn bộ chữ trên hình. Mở bằng Excel hoặc Google Sheets (UTF-8, tab).
    """
    cols = ["id", "status", "audio", "frame", "new_text", "ede", "vi", "ocr_text"]
    lines = ["\t".join(cols)]
    for r in rows:
        if r["status"] in REVIEW_STATUSES:
            vals = [r["id"], r["status"], r["audio"], r.get("frame") or "", r.get("new_text") or "",
                    r.get("ede") or r.get("ede_ocr") or "", r.get("vi") or r.get("vi_ocr") or "", r["ocr_text"]]
            lines.append("\t".join(v.replace("\t", " ") for v in vals))
    path.write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")


def cmd_report(args) -> None:
    rows, videos = [], {}
    for vid in video_ids(args.video):
        segs = read_jsonl(INTERIM / vid / "segments.jsonl")
        info_path = VIDEOS / vid / "info.json"
        info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
        videos[vid] = {"title": info.get("title"), "duration_min": round((info.get("duration") or 0) / 60, 1),
                       "clips": len(segs)}
        if "rights" not in info:
            print(f"  CẢNH BÁO: bỏ qua {vid}, chưa rõ quyền sử dụng (chạy lại bước download)", file=sys.stderr)
            del videos[vid]
            continue
        origin = {"source": info.get("webpage_url"), **info["rights"]}
        rows += [{**r, **origin} for r in sorted(segs, key=lambda r: r["start"])]
    if not rows:
        sys.exit("Chưa có clip nào: chạy các bước download, ocr, segment trước.")
    cache: dict[str, np.ndarray] = {}

    def fingerprint(row: dict) -> np.ndarray:
        if row["id"] not in cache:
            cache[row["id"]] = envelope(ROOT / row["audio"])
        return cache[row["id"]]

    rows = label_rows(rows, fingerprint, min_conf=args.min_conf, min_dur=args.min_dur,
                      max_dur=max(20.0, args.max_dur))
    write_jsonl(OUT / "manifest.jsonl", rows)
    write_review(rows, OUT / "review.tsv")

    status = Counter(r["status"] for r in rows)
    ok = [r for r in rows if r["status"] == "ok"]
    for vid, v in videos.items():
        mine = [r for r in rows if r["video_id"] == vid]
        v["ok_clips"] = sum(r["status"] == "ok" for r in mine)
        v["ok_min"] = round(sum(r["duration"] for r in mine if r["status"] == "ok") / 60, 1)
        v["duplicate_share"] = round(sum(r["status"] == "duplicate" for r in mine) / max(1, len(mine)), 2)
    stats = {
        "videos": len(videos),
        "video_hours": round(sum(v["duration_min"] for v in videos.values()) / 60, 2),
        "clips": len(rows),
        "status": dict(status),
        "ok_hours": round(sum(r["duration"] for r in ok) / 3600, 2),
        "needs_transcript_hours": round(sum(r["duration"] for r in rows if r["status"] == "needs_transcript") / 3600, 2),
        "ok_mean_seconds": round(sum(r["duration"] for r in ok) / max(1, len(ok)), 2),
        "groups": len({r["group"] for r in ok}),
        "per_video": videos,
    }
    (OUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{stats['videos']} video, {stats['video_hours']} giờ. {stats['clips']} clip: " +
          ", ".join(f"{k} {v}" for k, v in status.most_common()))
    print(f"Dùng được: {len(ok)} clip, {stats['ok_hours']} giờ, trung bình {stats['ok_mean_seconds']} giây/clip, "
          f"{stats['groups']} khối.")
    for vid, v in videos.items():
        warn = "  <- phần lớn trùng video khác" if v["duplicate_share"] >= 0.6 else ""
        print(f"  {vid}: {v['ok_clips']}/{v['clips']} clip, {v['ok_min']} phút{warn}")
    print(f"Cần chép lời: {status.get('needs_transcript', 0)} clip, {stats['needs_transcript_hours']} giờ.")
    print(f"Manifest: {short(OUT / 'manifest.jsonl')}, thống kê: {short(OUT / 'stats.json')}, "
          f"bảng chép lời: {short(OUT / 'review.tsv')}")


def video_status(vid: str) -> dict:
    """Mỗi video đang ở bước nào, đọc từ các file kết quả (không cần biết tiến trình nào đang chạy)."""
    folder, work = VIDEOS / vid, INTERIM / vid
    info = json.loads((folder / "info.json").read_text(encoding="utf-8")) if (folder / "info.json").exists() else {}
    cues = read_jsonl(work / "cues.jsonl")
    segs = read_jsonl(work / "segments.jsonl")
    frames = len(list((work / "frames").glob("*.png"))) if (work / "frames").exists() else 0
    if segs:
        step = "segment xong"
    elif cues:
        step = "ocr xong, chờ segment"
    elif frames:
        step = f"đang OCR ({frames} khung đã lưu)"
    elif (folder / "region.json").exists():
        step = "đang đọc khung hình / chờ OCR"
    elif find_media(folder, "video") and find_media(folder, "audio"):
        step = "đã tải, chờ region"
    else:
        step = "chưa tải xong"
    return {"id": vid, "title": info.get("title") or "", "minutes": round((info.get("duration") or 0) / 60, 1),
            "step": step, "cues": len(cues), "clips": len(segs),
            "clip_min": round(sum(s["duration"] for s in segs) / 60, 1)}


def print_status(log: Path | None) -> None:
    import time  # noqa: PLC0415
    rows = [video_status(v) for v in video_ids(None)]
    done = sum(r["step"] == "segment xong" for r in rows)
    print(f"Hriăm, dữ liệu giọng nói ({time.strftime('%H:%M:%S')}): {done}/{len(rows)} video đã cắt xong, "
          f"{sum(r['clips'] for r in rows)} clip, {sum(r['clip_min'] for r in rows):.1f} phút audio\n")
    print(f"{'video':<13} {'phút':>5}  {'bước':<34} {'slide':>5} {'clip':>5}  tiêu đề")
    for r in rows:
        print(f"{r['id']:<13} {r['minutes']:>5}  {r['step']:<34} {r['cues']:>5} {r['clips']:>5}  {r['title'][:45]}")
    if (OUT / "stats.json").exists():
        stats = json.loads((OUT / "stats.json").read_text(encoding="utf-8"))
        print(f"\nReport gần nhất: {stats['clips']} clip, trạng thái {stats['status']}")
    if log and log.exists():
        tail = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines()
                if ln.strip() and "super()" not in ln and "Warning" not in ln][-6:]
        print(f"\nLog ({short(log)}):")
        print("\n".join(f"  {ln.strip()}" for ln in tail))


def cmd_status(args) -> None:
    import time  # noqa: PLC0415
    log = args.log or INTERIM / "run_playlist.log"
    while True:
        if args.watch:
            print("\033[2J\033[H", end="")  # xoá màn hình
        print_status(log)
        if not args.watch:
            return
        print(f"\n(làm mới mỗi {args.watch} giây, Ctrl+C để thoát)")
        time.sleep(args.watch)


def cmd_all(args) -> None:
    cmd_download(args)
    reader, vocab = ocr_reader(), EdeVocab.load()
    for vid in video_ids(args.video):
        if ocr_video(vid, reader, args) is not None:
            segment_video(vid, args, vocab)
    cmd_report(args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    steps = {"download": cmd_download, "region": cmd_region, "ocr": cmd_ocr, "segment": cmd_segment,
             "report": cmd_report, "all": cmd_all, "status": cmd_status}
    for name, func in steps.items():
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("--video", help="chỉ xử lý video có ID này")
        p.add_argument("--force", action="store_true", help="làm lại dù đã có kết quả")
        p.add_argument("--sources", type=Path, default=ROOT / "config" / "videos.yaml")
        p.add_argument("--max-height", type=int, default=720, help="độ phân giải video tối đa khi tải")
        p.add_argument("--region", type=Region.parse, help="vùng phụ đề y0,y1[,x0,x1] (tỉ lệ 0–1), bỏ qua tự dò")
        p.add_argument("--samples", type=int, default=12, help="số khung hình dùng để dò vùng phụ đề")
        p.add_argument("--fps", type=float, default=5, help="số khung hình đọc mỗi giây khi OCR")
        p.add_argument("--bright", type=int, default=200, help="ngưỡng sáng của chữ phụ đề (0–255)")
        p.add_argument("--mask", choices=["bright", "contrast"], default="bright",
                       help="bright: phụ đề chữ sáng đè lên video; contrast: chữ màu trên nền phẳng (slide)")
        p.add_argument("--max-dur", type=float, default=15.0, help="độ dài tối đa một clip (giây)")
        p.add_argument("--min-dur", type=float, default=1.0,
                       help="độ dài tối thiểu một clip (giây); bài dạy từng chữ, từng từ nên hạ xuống 0.4")
        p.add_argument("--min-conf", type=float, default=0.5, help="độ tin cậy OCR tối thiểu")
        p.add_argument("--watch", type=int, default=0, help="status: tự làm mới mỗi N giây")
        p.add_argument("--log", type=Path, help="status: file log cần hiện vài dòng cuối")
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
