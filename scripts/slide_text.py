#!/usr/bin/env python3
"""Đọc chữ trên từng slide bằng PaddleOCR và tách thành cặp Ê Đê – Việt theo màu chữ.

    python scripts/slide_text.py                  # mọi video đã có cues.jsonl
    python scripts/slide_text.py --video ID --force

Vì sao không dùng chữ của speech_dataset.py: EasyOCR sai mọi chữ chỉ Ê Đê có (docs/decisions.md, D3) và gộp hai
cột thành một dòng. Slide của kênh Ama Sakin luôn viết tiếng Ê Đê và nghĩa tiếng Việt bằng hai màu khác nhau, nên
chỗ đổi màu trên một dòng chính là ranh giới giữa hai ngôn ngữ.

Cần paddleocr (nên cài trong env riêng: pip install paddlepaddle paddleocr imageio-ffmpeg pyyaml).
Ra: data/interim/speech/<id>/slides_raw.jsonl, mỗi dòng một slide: start, end, lines [{text, at, conf, x, y}], trong đó
at là vị trí đổi màu (0–1). parse_slide() tách thành cặp khi cần, nên đổi cách tách không phải OCR lại.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import speech_dataset as sd  # noqa: E402
from compare_ocr import caron_to_breve, to_box  # noqa: E402


class Languages:
    """Đoán một mẩu chữ là Ê Đê hay Việt bằng tần suất từ (đã bỏ dấu, vì OCR hay sai dấu)."""

    def __init__(self) -> None:
        from collections import Counter  # noqa: PLC0415
        self.counts = {"ede": Counter(), "vi": Counter()}
        for path in (sd.ROOT / "data" / "dataset").glob("*.jsonl"):
            for row in sd.read_jsonl(path):
                for lang, counter in self.counts.items():
                    counter.update(self.tokens(row.get(lang) or ""))
        self.totals = {lang: sum(c.values()) for lang, c in self.counts.items()}

    @staticmethod
    def tokens(text: str) -> list[str]:
        return [k for t in text.split() if (k := "".join(c for c in sd.base_key(t) if c.isalpha()))]

    def score(self, text: str) -> float:
        """> 0: giống tiếng Ê Đê hơn; < 0: giống tiếng Việt hơn (log tỉ lệ xác suất trung bình mỗi từ)."""
        tokens = self.tokens(text)
        if not tokens:
            return 0.0
        logs = [np.log((self.counts["ede"][t] + 0.5) / self.totals["ede"])
                - np.log((self.counts["vi"][t] + 0.5) / self.totals["vi"]) for t in tokens]
        return float(np.mean(logs))


def color_split(crop: np.ndarray, min_distance: float = 60.0) -> float | None:
    """Vị trí đổi màu chữ theo chiều ngang (0–1), None nếu cả dòng một màu.

    Nền là màu trung vị; chữ là điểm khác nền rõ rệt. Duyệt mọi vị trí cắt, chọn chỗ màu trung bình hai bên khác nhất.
    """
    img = crop.astype(np.float32)
    background = np.median(img.reshape(-1, 3), axis=0)
    ink = np.linalg.norm(img - background, axis=2) > 70
    weight = ink.sum(axis=0).astype(np.float32)
    total = weight.sum()
    if total < 30:
        return None
    color = (img * ink[..., None]).sum(axis=0)
    left_w, left_c = np.cumsum(weight), np.cumsum(color, axis=0)
    right_w, right_c = total - left_w, left_c[-1] - left_c
    ok = (left_w > 0.12 * total) & (right_w > 0.12 * total)
    if not ok.any():
        return None
    distance = np.linalg.norm(left_c / np.maximum(left_w, 1)[:, None] - right_c / np.maximum(right_w, 1)[:, None], axis=1)
    distance = np.where(ok, distance, 0)
    best = int(distance.argmax())
    return best / crop.shape[1] if distance[best] >= min_distance else None


def cut_text(text: str, fraction: float) -> tuple[str, str]:
    """Cắt chữ ở khoảng trắng (hoặc dấu : và dấu ngoặc) gần vị trí đổi màu nhất."""
    at = fraction * len(text)
    spots = [i for i, c in enumerate(text) if c in " :("]
    if not spots:
        return text, ""
    i = min(spots, key=lambda s: abs(s - at))
    return text[:i], text[i:]


def tidy(text: str) -> str:
    """Bỏ số thứ tự, ký hiệu đáp án (A. B. C. D.), gạch đầu dòng, dấu ngoặc và dấu hai chấm thừa ở hai đầu."""
    text = re.sub(r"^\s*(?:[-–•·*+]+|\d{1,2}\s*[.)]|[A-D][.)](?=\s))\s*", "", sd.clean_text(text))
    return text.strip(" :()-–•.,")


def make_pair(left: str, right: str, languages: Languages, vocab: sd.EdeVocab) -> dict | None:
    """Hai mẩu chữ khác màu -> cặp (Ê Đê, Việt). Thứ tự do tần suất từ quyết định, không giả định Ê Đê đứng trước."""
    parts = [p for p in (tidy(left), tidy(right)) if p]
    if not parts:
        return None
    scores = [languages.score(p) for p in parts]
    if len(parts) == 1:
        if scores[0] <= 0:
            return None
        return {"ede": vocab.fix(caron_to_breve(parts[0])), "vi": ""}
    ede, vi = (0, 1) if scores[0] >= scores[1] else (1, 0)
    if scores[ede] <= 0:
        return None  # cả hai mẩu đều là tiếng Việt (tiêu đề, quảng cáo)
    return {"ede": vocab.fix(caron_to_breve(parts[ede])), "vi": parts[vi] if scores[vi] < 0 else ""}


SPEAKER = re.compile(r"^\s*(?:Y|H['’]?)\s?[^\W\d_]{2,12}\s*:\s*")  # "Y Nam: ..." trong slide hội thoại


def parse_line(line: dict, languages: Languages, vocab: sd.EdeVocab) -> dict | None:
    text = SPEAKER.sub("", line["text"])
    if "(" in text[3:]:  # "câu Ê Đê (nghĩa tiếng Việt)"
        left, _, right = text.partition("(")
    elif line["at"] is not None and text == line["text"]:
        left, right = cut_text(text, line["at"])
    else:
        left, _, right = text.partition(":")
    return make_pair(left, right, languages, vocab)


def parse_slide(slide: dict, languages: Languages, vocab: sd.EdeVocab) -> list[dict]:
    pairs = ((line, parse_line(line, languages, vocab)) for line in slide["lines"])
    return [{**pair, "conf": line["conf"]} for line, pair in pairs if pair]


def read_slide(ocr, frame: np.ndarray) -> list[dict]:
    result = ocr.predict(frame)[0]
    lines = []
    for poly, text, conf in zip(result["rec_polys"], result["rec_texts"], result["rec_scores"]):
        x, yc, h, text = to_box(poly, text)
        x1 = max(float(p[0]) for p in poly)
        crop = frame[max(0, int(yc - h / 2)):int(yc + h / 2), max(0, int(x)):int(x1)]
        if conf < 0.6 or crop.size == 0 or h < 12:
            continue
        at = color_split(crop)
        lines.append({"text": text, "at": None if at is None else round(at, 3), "conf": round(float(conf), 3),
                      "x": round(x), "y": round(yc), "w": round(x1 - x), "h": round(h)})
    return lines


def process(vid: str, ocr, force: bool) -> None:
    out = sd.INTERIM / vid / "slides_raw.jsonl"
    cues = sd.read_jsonl(sd.INTERIM / vid / "cues.jsonl")
    video = sd.find_media(sd.VIDEOS / vid, "video")
    if (out.exists() and not force) or not cues or not video:
        return
    rows, seen = [], []  # seen: slide đã đọc (ảnh thu nhỏ, kết quả); giáo viên hay quay lại slide cũ
    for cue in cues:
        if cue["end"] - cue["start"] < 5:  # chuyển cảnh, màn hình soạn thảo
            continue
        frame = sd.grab_frame(video, max(cue["start"], cue["end"] - 0.6))  # cuối slide: chữ đã hiện đủ
        if frame is None:
            continue
        thumb = frame[::4, ::4].astype(np.int16)
        lines = next((p for t, p in seen if (np.abs(t - thumb).max(axis=2) > 40).mean() < 0.003), None)
        if lines is None:
            lines = read_slide(ocr, frame)
            seen.append((thumb, lines))
        if lines:
            rows.append({"start": cue["start"], "end": cue["end"], "lines": lines})
    sd.write_jsonl(out, rows)
    print(f"{vid}: {len(rows)} slide, {sum(len(r['lines']) for r in rows)} dòng chữ, OCR {len(seen)} ảnh", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--video")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    from paddleocr import PaddleOCR  # noqa: PLC0415
    ocr = PaddleOCR(lang="vi", use_doc_orientation_classify=False, use_doc_unwarping=False,
                    use_textline_orientation=False, enable_mkldnn=False)
    for vid in sd.video_ids(args.video):
        process(vid, ocr, args.force)


if __name__ == "__main__":
    main()
