#!/usr/bin/env python3
"""Trích chữ song ngữ và đoạn đọc từ MỘT file bài giảng tải lên trang quản trị. Backend chạy script này như tiến trình riêng.

    python scripts/media_import.py <thư mục>     # thư mục chứa source.<đuôi>

Ra trong cùng thư mục: master.wav (âm thanh gốc, không xử lý), audio16k.wav, peaks.npy (vẽ sóng âm), slides/<n>.jpg,
result.json. Mỗi bước có kết quả rồi thì bỏ qua, nên chạy lại là chạy tiếp. Tiến độ in ra stdout, mỗi dòng "@@{json}".

Chỉ ĐỀ XUẤT: chữ do OCR đọc, mốc thời gian do mô hình dò. Người duyệt quyết định. File media không rời khỏi máy.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ede_ctc  # noqa: E402
import slide_text  # noqa: E402
import speech_dataset as sd  # noqa: E402

FORMATS = "mov,matroska,webm,avi,mp3,wav,ogg,flac,aac"  # chặn file giả dạng danh sách phát (m3u8...) trỏ tới file khác
PEAK_HZ = 50
W, H, FPS = 320, 180, 2
MIN_SLIDE = 2.0  # giây; ngắn hơn là hiệu ứng chuyển cảnh
MAX_HITS = 5


class ImportFailed(RuntimeError):
    """Lỗi có thông báo hiểu được cho người dùng."""


def say(**data) -> None:
    print("@@" + json.dumps(data, ensure_ascii=False), flush=True)


def ffmpeg(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sd.ffmpeg_exe(), "-v", "error", "-y", *args], capture_output=True)


# ---------------------------------------------------------------- âm thanh

def extract_audio(source: Path, folder: Path) -> Path | None:
    """master.wav giữ tần số và số kênh gốc, bắt đầu đúng mốc 0 của video; audio16k.wav cho mô hình."""
    master, mono = folder / "master.wav", folder / "audio16k.wav"
    if not mono.exists():
        done = ffmpeg("-format_whitelist", FORMATS, "-i", str(source), "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0",
                      "-c:a", "pcm_s16le", "-rf64", "auto", str(master))
        if done.returncode or not master.exists():
            master.unlink(missing_ok=True)
            return None
        part = folder / "audio16k.part.wav"
        if ffmpeg("-i", str(master), "-ac", "1", "-ar", str(sd.SR), "-c:a", "pcm_s16le", str(part)).returncode:
            raise ImportFailed("Không đọc được âm thanh trong file.")
        os.replace(part, mono)
    return mono


def peaks(audio: np.ndarray) -> np.ndarray:
    """Biên độ lớn nhất mỗi 20 ms, 0–255."""
    hop = sd.SR // PEAK_HZ
    n = len(audio) // hop
    top = np.abs(audio[:n * hop].astype(np.int32)).reshape(n, hop).max(axis=1)
    return (top * 255 / max(1, int(top.max(initial=1)))).astype(np.uint8)


def speech_regions(audio: np.ndarray) -> list[tuple[float, float]]:
    """Vùng có tiếng theo năng lượng. Chỉ là vùng có tiếng, không phải ranh giới từ."""
    energy = sd.frame_energy(audio)
    if not len(energy):
        return []
    quiet, loud = np.percentile(energy, [10, 95])
    return sd.split_by_silence(energy, 0, len(audio) / sd.SR, max(quiet * 2, loud * 0.06), min_gap=0.35, min_len=0.2, pad=0.08)


# ---------------------------------------------------------------- slide

def changed(a: np.ndarray, b: np.ndarray) -> float:
    """Phần khung hình khác nhau, tính theo ô 20×20: con trỏ chuột hay một dòng chữ hiện thêm chỉ đổi vài ô."""
    return float((np.abs(a - b).reshape(H // 20, 20, W // 20, 20).mean(axis=(1, 3)) > 8).mean())


def find_slides(frames, fps: float = FPS, cut: float = 0.12, still: float = 0.05) -> list[tuple[float, float]]:
    """Ranh giới slide: khung đổi nhiều so với khung trước VÀ khung kế tiếp đã đứng yên (bỏ qua lúc đang chuyển cảnh)."""
    cuts, ref, waiting, n = [0.0], None, None, 0
    for i, frame in enumerate(frames):
        n = i + 1
        if ref is None:
            ref = frame
        elif waiting is not None:
            if changed(frame, waiting) < still:
                cuts.append((i - 1) / fps)
                ref, waiting = frame, None
            else:
                waiting = frame if changed(frame, ref) > cut else None
        elif changed(frame, ref) > cut:
            waiting = frame
        else:
            ref = frame
    ends = [*cuts[1:], n / fps]
    return [(a, b) for a, b in zip(cuts, ends) if b - a >= MIN_SLIDE]


def small_frames(video: Path):
    proc = subprocess.Popen([sd.ffmpeg_exe(), "-v", "error", "-i", str(video), "-vf", f"fps={FPS},scale={W}:{H},format=gray",
                             "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        while len(raw := proc.stdout.read(W * H)) == W * H:
            yield np.frombuffer(raw, np.uint8).reshape(H, W).astype(np.int16)
    finally:
        proc.kill()
        proc.wait()


def read_slides(video: Path, folder: Path) -> list[dict]:
    """[{start, end, image, lines, vi_text}]. Slide giáo viên quay lại thì dùng lại chữ đã đọc."""
    import cv2  # noqa: PLC0415
    out = folder / "slides.json"
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    say(step="slides")
    spans = find_slides(small_frames(video))
    say(step="ocr", done=0, total=len(spans))
    from paddleocr import PaddleOCR  # noqa: PLC0415
    # bộ dò chữ nhỏ: nhanh gấp đôi bộ mặc định, chỉ sót chữ số đứng một mình; bộ đọc chữ giữ bản tốt nhất với chữ Ê Đê
    ocr = PaddleOCR(text_detection_model_name="PP-OCRv5_mobile_det", text_recognition_model_name="PP-OCRv6_medium_rec",
                    use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False,
                    enable_mkldnn=False)
    try:
        reader = sd.ocr_reader()  # PaddleOCR làm rụng chữ Việt có dấu, EasyOCR thì không
    except ImportError:
        reader = None
    (folder / "slides").mkdir(exist_ok=True)
    slides, seen = [], []
    for i, (start, end) in enumerate(spans):
        frame = sd.grab_frame(video, max(start, end - 0.6))  # cuối slide: chữ đã hiện đủ
        if frame is not None:
            thumb = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA).astype(np.int16)
            old = next((s for t, s in seen if (np.abs(t - thumb).max(axis=2) > 25).mean() < 0.003), None)
            if old is None:
                name = f"{len(seen)}.jpg"
                cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(folder / "slides" / name)
                lines = slide_text.read_slide(ocr, frame)
                vi_text = " ".join(t for *_, t, c in reader.readtext(frame) if c > 0.2) if reader and lines else ""
                old = {"image": name, "lines": lines, "vi_text": vi_text}
                seen.append((thumb, old))
            slides.append({"start": start, "end": end, **old})
        say(step="ocr", done=i + 1, total=len(spans))
    part = folder / "slides.part"
    part.write_text(json.dumps(slides, ensure_ascii=False), encoding="utf-8")
    os.replace(part, out)
    return slides


def read_slides_apart(video: Path, folder: Path) -> list[dict]:
    """OCR trong tiến trình con: xong là trả hết RAM trước khi nạp mô hình nghe (máy 16 GB không đủ cho cả hai)."""
    if not (folder / "slides.json").exists():
        child = subprocess.Popen([sys.executable, __file__, str(folder), "--child", "--slides"], stdin=subprocess.PIPE)
        if child.wait():
            raise ImportFailed("Không đọc được chữ trên slide. Xem worker.log trong thư mục của file.")
    return read_slides(video, folder)


# ---------------------------------------------------------------- ghép cặp Ê Đê – Việt

def join_boxes(lines: list[dict]) -> list[dict]:
    """Bộ dò chữ hay cắt "Adiê hjan: Trời mưa" thành hai khung sát nhau. Nối lại, chỉ khi dòng đó có dấu hai chấm."""
    out: list[dict] = []
    for line in sorted(lines, key=lambda b: b["x"]):
        h = line.get("h") or 30
        left = next((b for b in out if b.get("w") and abs(b["y"] - line["y"]) < 0.4 * h
                     and -0.5 * h < line["x"] - b["x"] - b["w"] < 1.2 * h and ":" in b["text"] + line["text"]), None)
        if left:
            left |= {"text": f"{left['text']} {line['text']}", "at": None, "conf": min(left["conf"], line["conf"]),
                     "w": line["x"] + line.get("w", 0) - left["x"]}
        else:
            out.append(dict(line))
    return sorted(out, key=lambda b: (b["y"], b["x"]))


NAME = re.compile(r"^\s*(?:Y\s|H['’])")  # tên người Ê Đê trước lời thoại


def read_pair(line: dict, languages, vocab) -> dict | None:
    pair = slide_text.parse_line(line, languages, vocab)
    if not pair and ":" in line["text"] and not NAME.match(line["text"]):  # "Hjan : Mưa" bị tưởng là lời của H Jan
        left, _, right = line["text"].partition(":")
        pair = slide_text.make_pair(left, right, languages, vocab)
    return pair


def pair_lines(lines: list[dict], languages, vocab) -> list[dict]:
    """Các mục Ê Đê trên một slide, kèm nghĩa nếu bố cục cho thấy rõ. Không rõ thì để trống nghĩa, không tự dịch.

    inline: hai thứ tiếng trên một dòng (khác màu, dấu hai chấm, ngoặc). columns: cùng hàng, hai cột. stacked: nghĩa ở dòng dưới.
    """
    items, alone, meanings = [], [], []
    for line in join_boxes(lines):
        pair = read_pair(line, languages, vocab)
        if pair and pair["vi"]:
            items.append({**pair, "raw": line["text"], "conf": line["conf"], "pairing": "inline", "at": (line["y"], line["x"])})
        elif pair:
            alone.append((line, pair))
        elif languages.score(slide_text.tidy(line["text"])) < 0:
            meanings.append(line)
    for line, pair in alone:
        h = line.get("h") or 30
        row = [m for m in meanings if abs(m["y"] - line["y"]) < 0.6 * h and m["x"] > line["x"]]
        below = [m for m in meanings if 0 < m["y"] - line["y"] < 2 * h and abs(m["x"] - line["x"]) < 3 * h]
        match = min(row, key=lambda m: m["x"], default=None) or min(below, key=lambda m: m["y"], default=None)
        if match:
            meanings.remove(match)
        items.append({"ede": pair["ede"], "vi": slide_text.tidy(match["text"]) if match else "",
                      "raw": line["text"] + (f" | {match['text']}" if match else ""), "conf": line["conf"],
                      "pairing": "none" if not match else "columns" if match in row else "stacked", "at": (line["y"], line["x"])})
    return sorted(items, key=lambda i: i["at"])


def collect_items(slides: list[dict], languages, vocab) -> list[dict]:
    """Mỗi cụm Ê Đê một mục cho cả file, nhớ mọi slide có nó."""
    from speech_spot import better_vietnamese  # noqa: PLC0415
    found: dict[str, dict] = {}
    for n, slide in enumerate(slides):
        for p in pair_lines(slide["lines"], languages, vocab):
            vi = better_vietnamese(p["vi"], slide["vi_text"]) if slide["vi_text"] else p["vi"]
            if len(vi.split()) < len(p["vi"].split()):
                vi = p["vi"]  # "Tri đang mưa" mà thành "Trời mưa" là đổi nghĩa; thà để lỗi chính tả cho người duyệt thấy
            item = found.setdefault(sd.norm_key(p["ede"]), {"slide": n, "slides": [], "raw": p["raw"], "ede": p["ede"], "vi": vi,
                                                            "conf": p["conf"], "pairing": p["pairing"], "hits": []})
            if vi and (not item["vi"] or p["pairing"] == "inline" != item["pairing"]):  # cùng dòng chắc hơn dòng dưới
                item |= {"ede": p["ede"], "vi": vi, "raw": p["raw"], "conf": p["conf"], "pairing": p["pairing"], "slide": n}
            if n not in item["slides"]:
                item["slides"].append(n)
    found.pop("", None)
    return list(found.values())


# ---------------------------------------------------------------- dò đoạn đọc

def min_score(key: str) -> float:
    """Điểm khớp thấp nhất được nhận. Cụm ngắn dễ khớp ngẫu nhiên nên đòi hỏi cao hơn."""
    return -2.0 if len(key) >= 5 else -0.7


def choose_hits(hits: list[tuple[int, int, int, float]], keys: list[str]) -> list[tuple[int, int, int, float]]:
    """Một đoạn audio chỉ thuộc một cụm: cụm từ 5 chữ trở lên chọn trước, rồi theo điểm."""
    taken: list[tuple[int, int]] = []
    kept = []
    for i, a, b, score in sorted(hits, key=lambda h: (len(keys[h[0]]) < 5, -h[3])):
        if score >= min_score(keys[i]) and not any(a < y and b > x for x, y in taken):
            taken.append((a, b))
            kept.append((i, a, b, score))
    return kept


def align(items: list[dict], slides: list[dict], audio: np.ndarray, folder: Path) -> None:
    """Dò từng cụm trong âm thanh của chính các slide có nó. Điền hits: [{start, end, score}], điểm cao trước."""
    todo = [(n, [i for i in items if n in i["slides"] and len(ede_ctc.romanize(i["ede"])) >= 3]) for n in range(len(slides))]
    todo = [(n, group) for n, group in todo if group]
    total = sum(slides[n]["end"] - slides[n]["start"] for n, _ in todo)
    say(step="align", done=0, total=round(total))
    cache = folder / "emissions"
    cache.mkdir(exist_ok=True)
    listener, energy, done = None, sd.frame_energy(audio), 0.0
    samples = audio.astype(np.float32) / 32768
    for n, group in todo:
        start, end = slides[n]["start"], min(slides[n]["end"], len(audio) / sd.SR)
        for t in np.arange(start, end, 60.0):  # từng phút, để chạy tiếp được và tiến độ nhích đều
            path = cache / f"{n}_{int(t - start)}.npy"
            if not path.exists():
                listener = listener or ede_ctc.Listener()
                part = listener.logp(samples[int(t * sd.SR):int(min(t + 60, end) * sd.SR)])
                with (cache / "part").open("wb") as f:
                    np.save(f, part.astype(np.float16))
                os.replace(cache / "part", path)
            done += min(60.0, end - t)
            say(step="align", done=round(done), total=round(total))
        logp = [np.load(cache / f"{n}_{int(t - start)}.npy").astype(np.float32) for t in np.arange(start, end, 60.0)]
        if not logp:
            continue
        keys = [ede_ctc.romanize(i["ede"]) for i in group]
        for i, a, b, score in choose_hits(ede_ctc.spot(np.concatenate(logp), keys), keys):
            group[i]["hits"].append({
                "start": round(max(0.0, sd.refine(energy, start + a * ede_ctc.FRAME - 0.08, window=0.1)), 2),
                "end": round(min(len(audio) / sd.SR, sd.refine(energy, start + b * ede_ctc.FRAME + 0.12, window=0.1)), 2),
                "score": score})
    for item in items:
        item["hits"] = sorted((h for h in item["hits"] if h["end"] > h["start"]), key=lambda h: -h["score"])[:MAX_HITS]


# ---------------------------------------------------------------- chạy

def run(folder: Path) -> dict:
    source = next(iter(sorted(folder.glob("source.*"))), None)
    if not source:
        raise ImportFailed("Không tìm thấy file đã tải lên.")
    say(step="audio")
    wav, info = extract_audio(source, folder), sd.probe(source)
    has_video = bool(info["width"]) and ffmpeg("-format_whitelist", FORMATS, "-i", str(source), "-map", "0:v:0", "-frames:v", "1",
                                               "-f", "null", "-").returncode == 0
    if not wav and not has_video:
        raise ImportFailed("File không có hình và tiếng đọc được. Hãy thử xuất lại file dạng MP4.")
    audio = None
    if wav:
        import soundfile as sf  # noqa: PLC0415
        audio, _ = sf.read(wav, dtype="int16")
        np.save(folder / "peaks.npy", peaks(audio))
    slides, items = [], []
    if has_video:
        slides = read_slides_apart(source, folder)
        items = collect_items(slides, slide_text.Languages(), sd.EdeVocab.load())
        if audio is not None and items:
            align(items, slides, audio, folder)
    return {"duration": info["duration"] or (len(audio) / sd.SR if audio is not None else 0), "has_video": has_video,
            "has_audio": audio is not None, "speech": speech_regions(audio) if audio is not None else [],
            "slides": [{"start": s["start"], "end": s["end"], "image": s["image"], "lines": [x["text"] for x in s["lines"]]}
                       for s in slides],
            "items": [{k: i[k] for k in ("slide", "raw", "ede", "vi", "conf", "pairing", "hits")} for i in items],
            "versions": {"pipeline": "media-import-v1", "ocr": "PaddleOCR + EasyOCR", "align": ede_ctc.REPO, "vad": "energy"}}


def die_with_parent() -> None:
    """Backend giữ đầu ghi của stdin. Backend tắt thì stdin đóng, script cũng dừng, không chạy mồ côi."""
    # Giữ đầu đọc ở chỗ riêng và thay stdin bằng rỗng: ffmpeg mà thừa hưởng ống đang bị chờ đọc thì treo luôn trên Windows
    pipe = os.dup(0)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.close(empty)

    def watch() -> None:
        while os.read(pipe, 1):
            pass
        os._exit(3)
    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    folder = Path(sys.argv[1])
    if "--child" in sys.argv:
        die_with_parent()
    if "--slides" in sys.argv:
        read_slides(next(folder.glob("source.*")), folder)
        return
    try:
        result = run(folder)
    except ImportFailed as exc:
        say(error=str(exc))
        sys.exit(2)
    part = folder / "result.part"
    part.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    os.replace(part, folder / "result.json")
    say(step="done")


if __name__ == "__main__":
    main()
