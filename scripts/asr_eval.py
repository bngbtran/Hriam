#!/usr/bin/env python3
"""Đo bộ nghe tiếng Ê Đê (ede_ctc.rank) trên clip cắt từ bài giảng, và chọn mức thưởng độ dài.

    python scripts/asr_eval.py

Danh sách câu giống lúc chạy thật: từ điển, câu ví dụ, cùng mọi cụm trên slide. Mức thưởng được chọn trên các video khác
rồi đo trên video còn lại (leave-one-video-out), nên con số không bị chỉnh theo chính dữ liệu đo.

Mỗi mẫu được nghe riêng từ file wav, đúng như lúc web nhận một lượt nói. Không cắt từ kết quả nghe cả video: cách đó cho mô
hình nghe cả câu xung quanh nên từng báo 92%, cao hơn nhiều so với dùng thật.

Con số này vẫn LẠC QUAN hơn thực tế: mẫu chỉ có một giọng, thu rõ, và được chính mô hình này chọn ra vì nghe khớp. Muốn biết
chất lượng với người dùng thật cần ghi âm giọng khác.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ede_ctc  # noqa: E402
import speech_dataset as sd  # noqa: E402

BONUSES = (0.0, 1.0, 2.0, 3.0)
PER_PHRASE = 2  # một cụm đọc lặp nhiều lần: chỉ lấy vài lần để không lấn át cụm khác
OUT = sd.OUT / "tts" / "asr_eval.json"


def phrase_list(clips: list[dict]) -> list[str]:
    data = json.loads((sd.ROOT / "data" / "dictionary" / "dictionary_full.json").read_text(encoding="utf-8"))["entries"]
    phrases = [e["headword"] for e in data] + [x["ede"] for e in data for s in e["senses"] for x in s.get("examples") or []
                                               if len(x["ede"].split()) <= 12] + [c["text"] for c in clips]
    seen: dict[str, str] = {}
    for p in phrases:  # so theo chữ đã bỏ dấu: mô hình không phân biệt được "Hjan" và "Hjăn"
        seen.setdefault(ede_ctc.romanize(p), p)
    return [p for k, p in seen.items() if k]


def isolated(listener: ede_ctc.Listener, path: Path) -> np.ndarray:
    import soundfile as sf  # noqa: PLC0415
    audio, _ = sf.read(path, dtype="float32")
    return listener.logp(ede_ctc.with_silence(audio))


def main() -> None:
    clips = sd.read_jsonl(sd.OUT / "tts" / "manifest.jsonl")
    if not clips:
        sys.exit("Chưa có data/speech/tts/manifest.jsonl, chạy speech_spot.py build trước.")
    phrases = phrase_list(clips)
    index = {ede_ctc.romanize(p): i for i, p in enumerate(phrases)}
    listener = ede_ctc.Listener()
    hits: dict[str, list] = {}
    per_phrase: dict[str, int] = {}
    for c in clips:
        key = ede_ctc.romanize(c["text"])
        per_phrase[key] = per_phrase.get(key, 0) + 1
        if per_phrase[key] > PER_PHRASE:
            continue
        logp = isolated(listener, sd.ROOT / c["path"])
        row = []
        for bonus in BONUSES:
            top = [i for i, _ in ede_ctc.rank(logp, phrases, top=5, bonus=bonus)]
            row.append((top[:1] == [index[key]], index[key] in top))
        hits.setdefault(c["video_id"], []).append(row)
        print(".", end="", flush=True)
    print()
    table = {v: np.array(rows, float) for v, rows in hits.items()}  # (clip, mức thưởng, [top1, top5])
    everything = np.concatenate(list(table.values()))
    folds = []
    for vid, own in table.items():
        rest = np.concatenate([t for v, t in table.items() if v != vid]) if len(table) > 1 else own
        best = int(rest.mean(axis=0)[:, 1].argmax())
        folds.append({"video": vid, "clips": len(own), "bonus": BONUSES[best], "top1": round(own[:, best, 0].mean(), 3),
                      "top5": round(own[:, best, 1].mean(), 3), "top5_without_bonus": round(own[:, 0, 1].mean(), 3)})
    n = sum(f["clips"] for f in folds)
    report = {"clips": n, "phrases": len(phrases),
              "top1": round(sum(f["top1"] * f["clips"] for f in folds) / n, 3),
              "top5": round(sum(f["top5"] * f["clips"] for f in folds) / n, 3),
              "best_bonus_overall": BONUSES[int(everything.mean(axis=0)[:, 1].argmax())],
              "by_bonus": {str(b): [round(float(x), 3) for x in everything.mean(axis=0)[i]] for i, b in enumerate(BONUSES)},
              "folds": folds}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
