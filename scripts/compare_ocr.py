"""Phase 0: so EasyOCR và PaddleOCR trên 10 ảnh khung hình có chữ Ê Đê.

python scripts/compare_ocr.py run --engine easyocr   # mỗi engine có thể chạy trong một env riêng
python scripts/compare_ocr.py run --engine paddle
python scripts/compare_ocr.py report                 # gộp kết quả ra docs/phase0_ocr.json

Ảnh: data/interim/phase0_ocr/frames/<video>_<giây>.png. Đáp án: scripts/tests/fixtures/ocr_truth.json.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.core.ede_alphabet import SPECIAL, graphemes  # noqa: E402
from text_metrics import align, recall  # noqa: E402

TRUTH = ROOT / "scripts" / "tests" / "fixtures" / "ocr_truth.json"
WORK = ROOT / "data" / "interim" / "phase0_ocr"
Box = tuple[float, float, float, str]  # x trái, tâm y, chiều cao, chữ


def to_box(poly, text: str) -> Box:
    """Đa giác 4 điểm của OCR -> Box."""
    xs, ys = [float(p[0]) for p in poly], [float(p[1]) for p in poly]
    return min(xs), (min(ys) + max(ys)) / 2, max(ys) - min(ys), text


def join_lines(boxes: list[Box]) -> str:
    """Ghép các hộp chữ theo thứ tự đọc: trên xuống, trái sang phải."""
    lines: list[tuple[float, list[tuple[float, str]]]] = []
    for x, y, h, text in sorted(boxes, key=lambda b: b[1]):
        if lines and abs(y - lines[-1][0]) < 0.5 * h:
            lines[-1][1].append((x, text))
        else:
            lines.append((y, [(x, text)]))
    return "\n".join(" ".join(t for _, t in sorted(parts)) for _, parts in lines)


def make_engine(name: str) -> Callable:
    """Trả hàm đọc: ảnh BGR -> chữ."""
    if name == "easyocr":
        import easyocr

        reader = easyocr.Reader(["vi"], gpu=False, verbose=False)
        return lambda img: join_lines([to_box(b, t) for b, t, _ in reader.readtext(img)])
    from paddleocr import PaddleOCR

    ocr = PaddleOCR(
        lang="vi",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
    )

    def read(img) -> str:
        r = ocr.predict(img)[0]
        pairs = zip(r["rec_polys"], r["rec_texts"], strict=True)
        return join_lines([to_box(p, t) for p, t in pairs])

    return read


def run(engine: str) -> None:
    """OCR 10 ảnh, lưu chữ và thời gian."""
    import cv2

    read, out = make_engine(engine), []
    for f in json.loads(TRUTH.read_text(encoding="utf-8"))["frames"]:
        img = cv2.imread(str(WORK / "frames" / f"{f['video']}_{f['t']}.png"))
        x0, y0, x1, y1 = f["box"]
        start = time.perf_counter()
        text = read(img[y0:y1, x0:x1])
        out.append({"text": text, "seconds": round(time.perf_counter() - start, 2)})
    path = WORK / f"{engine}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def normalize(text: str) -> list[str]:
    """Bỏ khoảng trắng, hoa thường; quy các kiểu dấu nháy về một."""
    return graphemes("".join(text.lower().replace("’", "'").replace("ɓ", "ƀ").split()))


def caron_to_breve(text: str) -> str:
    """PaddleOCR đọc dấu trăng thành dấu móc (ŭ -> ǔ) và ƀ thành ħ. Ê Đê không có nguyên âm mang dấu móc."""
    nfd = unicodedata.normalize("NFD", text.replace("ħ", "ƀ").replace("Ħ", "Ƀ"))
    fixed = re.sub(r"([aeiou][\u0302\u031b]?)\u030c", lambda m: m[1] + "\u0306", nfd, flags=re.I)
    return unicodedata.normalize("NFC", fixed)


def score(truth: list[str], hyps: list[str]) -> dict:
    """Độ chính xác ký tự gộp, và số chữ chỉ Ê Đê có được đọc đúng."""
    errors = total = hit = special = 0
    for ref, hyp in zip(truth, hyps, strict=True):
        r, h = normalize(ref), normalize(hyp)
        errors, total = errors + align(r, h)[0], total + len(r)
        a, b = recall(r, h, SPECIAL)
        hit, special = hit + a, special + b
    return {
        "char_accuracy": round(1 - errors / total, 4),
        "chars": total,
        "special_correct": hit,
        "special_total": special,
    }


def report() -> None:
    """In và lưu bảng so sánh."""
    truth = [f["text"] for f in json.loads(TRUTH.read_text(encoding="utf-8"))["frames"]]
    result = {}
    for path in sorted(WORK.glob("*.json")):
        rows = json.loads(path.read_text(encoding="utf-8"))
        hyps = [r["text"] for r in rows]
        result[path.stem] = {
            "raw": score(truth, hyps),
            "caron_to_breve": score(truth, [caron_to_breve(h) for h in hyps]),
            # trung vị: một ảnh có thể bị máy ngủ giữa chừng làm sai tổng
            "seconds_median": statistics.median(r["seconds"] for r in rows),
        }
    text = json.dumps(result, ensure_ascii=False, indent=1)
    (ROOT / "docs" / "phase0_ocr.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cmd", choices=["run", "report"])
    parser.add_argument("--engine", choices=["easyocr", "paddle"], default="easyocr")
    args = parser.parse_args()
    run(args.engine) if args.cmd == "run" else report()
