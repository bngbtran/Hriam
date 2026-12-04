#!/usr/bin/env python3
"""Chuẩn bị dữ liệu và đánh giá giọng đọc Ê Đê. Phần train chạy trên GPU: notebooks/train_tts_kaggle.ipynb.

    python scripts/tts_train.py prepare                 # clip đã duyệt (train.jsonl) -> data/speech/tts/hf/
    python scripts/tts_train.py prepare --pending       # dùng cả clip chưa duyệt, để thử pipeline
    python scripts/tts_train.py evaluate --model facebook/mms-tts-bdq --name ba-na
    python scripts/tts_train.py evaluate --model models/tts-ede --name ede-v1 --baseline data/speech/tts/eval/ba-na.json

evaluate cho mô hình đọc các cụm KHÔNG có trong tập train, rồi mô hình CTC nghe lại và so với chữ đã bỏ dấu (CER). Đây
chỉ là phép đo tự động để loại bản hỏng; chọn bản phát hành vẫn cần người bản ngữ nghe. Có --baseline thì thoát mã 1 khi
mô hình mới không tốt hơn (quality gate). Đặt MLFLOW_TRACKING_URI để ghi kết quả vào MLflow.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ede_ctc  # noqa: E402
import ede_tts  # noqa: E402
from text_metrics import cer  # noqa: E402

TTS = ROOT / "data" / "speech" / "tts"
BAHNAR = set("abcdeghijklmnoprstuwy'-âêôăĕĭŏŭơưđ̆ ")  # bộ chữ của facebook/mms-tts-bdq


def is_test(text: str, share: float = 0.1) -> bool:
    """Chia theo cụm chữ: mọi lần đọc cùng một cụm nằm cùng một tập, nên tập test luôn là cụm chưa từng train."""
    digest = hashlib.sha1(ede_ctc.romanize(text).encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF < share


def load_rows(pending: bool) -> list[dict]:
    path = TTS / ("manifest.jsonl" if pending else "train.jsonl")
    if not path.exists():
        sys.exit(f"Chưa có {path.relative_to(ROOT)}. " + ("Chạy speech_spot.py build." if pending else
                                                         "Duyệt clip rồi chạy: python -m app.cli export-clips"))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def prepare(args) -> None:
    out = TTS / "hf"
    shutil.rmtree(out, ignore_errors=True)
    counts = {}
    for split in ("train", "test"):
        (out / split).mkdir(parents=True)
        rows = [r for r in load_rows(args.pending) if is_test(r["text"]) == (split == "test")]
        with (out / split / "metadata.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["file_name", "text"])
            for r in rows:
                name = Path(r["path"]).name
                shutil.copyfile(ROOT / r["path"], out / split / name)
                writer.writerow([name, ede_tts.prepare(r["text"], BAHNAR)])
        counts[split] = len(rows)
    print(json.dumps(counts))


def evaluate(args) -> None:
    import numpy as np
    rows = load_rows(args.pending)
    texts = sorted({r["text"] for r in rows if is_test(r["text"])})
    random.Random(0).shuffle(texts)
    texts = texts[:args.limit]
    if not texts:
        sys.exit("Tập test trống.")
    speaker, listener = ede_tts.NativeSpeaker(args.model, 1.0), ede_ctc.Listener()
    results = []
    for text in texts:
        heard = ede_ctc.greedy(listener.logp(speaker.say(text)))
        results.append({"text": text, "heard": heard, "cer": round(cer(ede_ctc.romanize(text), heard), 3)})
    report = {"name": args.name, "model": args.model, "phrases": len(results),
              "cer": round(float(np.mean([r["cer"] for r in results])), 4), "results": results}
    path = TTS / "eval" / f"{args.name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{args.name}: CER {report['cer']} trên {len(results)} cụm")
    if os.environ.get("MLFLOW_TRACKING_URI"):
        import mlflow
        mlflow.set_experiment("tts-ede")
        with mlflow.start_run(run_name=args.name):
            mlflow.log_params({"model": args.model, "phrases": len(results)})
            mlflow.log_metric("cer", report["cer"])
            mlflow.log_artifact(str(path))
    if args.baseline:
        base = json.loads(args.baseline.read_text(encoding="utf-8"))
        if [r["text"] for r in base["results"]] != [r["text"] for r in results]:
            sys.exit("Hai lần đánh giá dùng tập cụm khác nhau, không so được.")
        if report["cer"] >= base["cer"]:
            sys.exit(f"KHÔNG ĐẠT: {report['cer']} không tốt hơn {base['name']} ({base['cer']})")
        print(f"ĐẠT: tốt hơn {base['name']} ({base['cer']}). Bước tiếp: người bản ngữ nghe thử.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("cmd", choices=["prepare", "evaluate"])
    parser.add_argument("--pending", action="store_true", help="dùng clip chưa duyệt (manifest.jsonl)")
    parser.add_argument("--model", default=ede_tts.TTS_REPO)
    parser.add_argument("--name", default="ba-na")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--limit", type=int, default=60)
    args = parser.parse_args()
    prepare(args) if args.cmd == "prepare" else evaluate(args)


if __name__ == "__main__":
    main()
