#!/usr/bin/env python3
"""Dựng cặp (audio, chữ Ê Đê) từ video bài giảng: dò từng cụm trên slide trong audio của chính slide đó.

    python scripts/speech_spot.py emit     # chạy mô hình CTC, lưu xác suất (chậm: khoảng bằng thời lượng video trên CPU)
    python scripts/speech_spot.py build    # dò cụm, chọn ngưỡng bằng mồi nhử, cắt clip, ghi manifest
    python scripts/speech_spot.py pairs    # xuất mọi cặp chữ Ê Đê - Việt trên slide, kể cả cụm không có giọng đọc

Chọn ngưỡng: mỗi slide dò thêm các cụm MỒI NHỬ cùng độ dài lấy từ video khác (không xuất hiện trong video này). Mồi
nhử lọt qua ngưỡng là báo nhầm, nên tỉ lệ mồi nhử / cụm thật ước lượng phần clip sai. Ngưỡng là mức lỏng nhất mà tỉ lệ
đó không vượt --max-fdr.

Vào: slides_raw.jsonl (scripts/slide_text.py), audio16k.wav. Ra: data/speech/tts/clips/, manifest.jsonl, stats.json.
Clip vẫn cần người bản ngữ duyệt: mô hình chỉ nghe chữ đã bỏ dấu, và chữ lấy từ OCR.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ede_ctc  # noqa: E402
import slide_text  # noqa: E402
import speech_dataset as sd  # noqa: E402
from app.core.ede_alphabet import is_valid_ede  # noqa: E402

OUT = sd.OUT / "tts"
MIN_CHARS = 5  # cụm ngắn hơn dễ khớp ngẫu nhiên
# Không bao giờ nhận điểm thấp hơn mức này: cụm dài có quá ít mồi nhử cùng độ dài nên tỉ lệ sai bị ước lượng thấp. Chữ máy
# nghe được ở vài clip dưới -2 giống tiếng Việt ("congphiic") chứ không giống cụm cần tìm. Chưa có người nghe lại.
FLOOR = -2.0
DECOYS = 3  # số mồi nhử cho mỗi cụm thật; càng nhiều thì ngưỡng càng ít dao động


def emit(args) -> None:
    import soundfile as sf  # noqa: PLC0415
    listener = None
    for vid in sd.video_ids(args.video):
        out = sd.INTERIM / vid / "emissions.npy"
        if out.exists() and not args.force:
            continue
        wav = sd.extract_audio(vid, False)
        if not wav:
            continue
        listener = listener or ede_ctc.Listener()
        audio, _ = sf.read(wav, dtype="float32")
        np.save(out, listener.logp(audio).astype(np.float16))
        print(f"{vid}: {len(audio) / sd.SR / 60:.1f} phút", flush=True)


def broken(text: str) -> bool:
    return any(sd.lost_vowel(w) for w in text.split())


def slide_phrases(slide: dict) -> dict[str, dict]:
    """Các cụm Ê Đê khác nhau trên slide, khoá là chữ đã bỏ dấu."""
    out: dict[str, dict] = {}
    for pair in slide["pairs"]:
        key = ede_ctc.romanize(pair["ede"])
        # chữ số, "A/B" không đọc như viết; từ mất nguyên âm là chữ chắc chắn sai
        if len(key) >= MIN_CHARS and is_valid_ede(pair["ede"]) and "/" not in pair["ede"] and not broken(pair["ede"]):
            out.setdefault(key, pair)
    return out


def better_vietnamese(vi: str, slide_text_vi: str) -> str:
    """PaddleOCR làm rụng chữ Việt có dấu ("công vic"). Tìm đoạn giống nhất trong chữ EasyOCR của cùng slide."""
    if not vi:
        return ""
    target, tokens = ede_ctc.romanize(vi), slide_text_vi.split()
    best, best_score = vi, 0.6
    n = len(vi.split())
    for size in range(max(1, n - 1), n + 3):
        for i in range(len(tokens) - size + 1):
            piece = " ".join(tokens[i:i + size])
            score = SequenceMatcher(None, target, ede_ctc.romanize(piece)).ratio()
            if score > best_score:
                best, best_score = piece, score
    return best.strip(" ()-:.,")


def choose_threshold(real: list[float], decoy: list[float], max_fdr: float) -> tuple[float, float]:
    """(ngưỡng, tỉ lệ sai ước lượng) lỏng nhất mà số mồi nhử lọt qua / số cụm thật lọt qua <= max_fdr."""
    best = (0.01, 0.0)
    for t in sorted(set(real), reverse=True):
        n_real, n_decoy = sum(s >= t for s in real), sum(s >= t for s in decoy)
        if n_decoy / DECOYS / n_real <= max_fdr:
            best = (t, n_decoy / DECOYS / n_real)
    return best


def build(args) -> None:
    import soundfile as sf  # noqa: PLC0415
    rng = random.Random(0)
    languages, vocab = slide_text.Languages(), sd.EdeVocab.load()
    slides = {v: [{**s, "pairs": slide_text.parse_slide(s, languages, vocab)}
                  for s in sd.read_jsonl(sd.INTERIM / v / "slides_raw.jsonl")] for v in sd.video_ids(args.video)}
    own = {v: {k for s in rows for k in slide_phrases(s)} for v, rows in slides.items()}
    real, decoys = [], []
    for vid, rows in slides.items():
        path = sd.INTERIM / vid / "emissions.npy"
        if not rows or not path.exists():
            print(f"{vid}: thiếu slides_raw.jsonl hoặc emissions.npy, bỏ qua")
            continue
        seconds = sf.info(sd.INTERIM / vid / "audio16k.wav").duration
        emissions = ede_ctc.restore_time(np.load(path).astype(np.float32), seconds)
        pool = sorted(k for v, keys in own.items() if v != vid for k in keys if k not in own[vid])
        for slide in rows:
            phrases = slide_phrases(slide)
            keys = list(phrases)
            fake = []
            for key in keys:
                near = sorted((k for k in pool if k not in fake), key=lambda k: (abs(len(k) - len(key)), rng.random()))
                fake += near[:DECOYS]
            a = int(slide["start"] / ede_ctc.FRAME)
            segment = emissions[a:int(slide["end"] / ede_ctc.FRAME)]
            for i, f0, f1, score in ede_ctc.spot(segment, keys + fake):
                hit = {"video_id": vid, "start": (a + f0) * ede_ctc.FRAME, "end": (a + f1) * ede_ctc.FRAME, "score": score,
                       "key": (keys + fake)[i]}
                if i < len(keys):
                    real.append({**hit, "ede": phrases[keys[i]]["ede"], "vi": phrases[keys[i]]["vi"],
                                 "ocr_conf": phrases[keys[i]]["conf"]})
                else:
                    decoys.append(hit)
    # cụm ngắn dễ khớp ngẫu nhiên hơn, nên mỗi nhóm độ dài có ngưỡng riêng
    bins = [(MIN_CHARS, 8), (9, 14), (15, 999)]
    kept, thresholds = [], []
    for lo, hi in bins:
        r = [h for h in real if lo <= len(h["key"]) <= hi]
        d = [h["score"] for h in decoys if lo <= len(h["key"]) <= hi]
        t, fdr = choose_threshold([h["score"] for h in r], d, args.max_fdr) if r else (0.01, 0.0)
        t = max(t, FLOOR)
        ok = [h for h in r if h["score"] >= t]
        fdr = sum(s >= t for s in d) / DECOYS / max(1, len(ok))
        kept += ok
        thresholds.append({"chars": f"{lo}-{hi}", "threshold": t, "estimated_fdr": round(fdr, 3),
                           "kept": len(ok), "found": len(r)})

    # không xoá clip cũ: clip đã duyệt trong database còn trỏ tới file; cùng một đoạn luôn ra cùng tên file
    rows_out = []
    for vid in slides:
        mine = sorted((h for h in kept if h["video_id"] == vid), key=lambda h: -h["score"])
        if not mine:
            continue
        audio, sr = sf.read(sd.INTERIM / vid / "audio16k.wav", dtype="int16")
        cues = sd.read_jsonl(sd.INTERIM / vid / "cues.jsonl")
        energy = sd.frame_energy(audio)
        info = json.loads((sd.VIDEOS / vid / "info.json").read_text(encoding="utf-8"))
        taken: list[tuple[float, float]] = []
        (OUT / "clips" / vid).mkdir(parents=True, exist_ok=True)
        for h in mine:  # điểm cao giữ trước; cụm con nằm trong cụm dài hơn thì bỏ
            if any(h["start"] < b and h["end"] > a for a, b in taken):
                continue
            start = sd.refine(energy, h["start"] - 0.08, window=0.1)
            end = min(len(audio) / sr, sd.refine(energy, h["end"] + 0.12, window=0.1))
            taken.append((h["start"], h["end"]))
            path = OUT / "clips" / vid / f"{vid}_{int(start * 100):07d}.wav"
            sf.write(path, audio[int(start * sr):int(end * sr)], sr, subtype="PCM_16")
            vietnamese = better_vietnamese(h["vi"], " ".join(c["text"] for c in cues if c["start"] <= h["start"] <= c["end"]))
            rows_out.append({"path": sd.short(path).replace("\\", "/"), "text": h["ede"], "vi": vietnamese,
                             "duration": round(end - start, 2), "score": h["score"], "start": round(start, 2),
                             "end": round(end, 2), "video_id": vid, "source": info.get("webpage_url"),
                             **info.get("rights", {}), "status": "pending"})
    rows_out.sort(key=lambda r: r["path"])
    sd.write_jsonl(OUT / "manifest.jsonl", rows_out)
    stats = {"clips": len(rows_out), "minutes": round(sum(r["duration"] for r in rows_out) / 60, 1),
             "unique_phrases": len({r["text"] for r in rows_out}), "videos": len({r["video_id"] for r in rows_out}),
             "max_fdr": args.max_fdr, "thresholds": thresholds, "decoys_found": len(decoys)}
    (OUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=1))


def pairs(args) -> None:
    """Dữ liệu chữ: mỗi cụm Ê Đê một dòng, kèm nghĩa, video, đã có trong từ điển chưa và số mẫu giọng."""
    data = json.loads((sd.ROOT / "data" / "dictionary" / "dictionary_full.json").read_text(encoding="utf-8"))["entries"]
    known = {e["headword"].lower() for e in data} | {x["ede"].lower().strip(" .?!") for e in data for s in e["senses"]
                                                     for x in s.get("examples") or []}
    voices = Counter(r["text"].lower() for r in sd.read_jsonl(OUT / "manifest.jsonl"))
    languages, vocab = slide_text.Languages(), sd.EdeVocab.load()
    rows: dict[str, dict] = {}
    for vid in sd.video_ids(args.video):
        cues = sd.read_jsonl(sd.INTERIM / vid / "cues.jsonl")
        info = json.loads((sd.VIDEOS / vid / "info.json").read_text(encoding="utf-8"))
        for slide in sd.read_jsonl(sd.INTERIM / vid / "slides_raw.jsonl"):
            text_vi = " ".join(c["text"] for c in cues if c["start"] < slide["end"] and c["end"] > slide["start"])
            for p in slide_text.parse_slide(slide, languages, vocab):
                key = p["ede"].lower()
                if not is_valid_ede(p["ede"]) or broken(p["ede"]):
                    continue
                row = rows.setdefault(key, {"ede": p["ede"], "vi": "", "ocr_conf": p["conf"], "source": None,
                                            "license": info.get("rights", {}).get("license"), "videos": [],
                                            "in_dictionary": key in known, "recordings": voices[key], "status": "pending"})
                if p["vi"] and not row["vi"]:
                    row["vi"] = better_vietnamese(p["vi"], text_vi)
                    row["source"] = f"{info.get('webpage_url')}&t={int(slide['start'])}s"
                if vid not in row["videos"]:
                    row["videos"].append(vid)
    out = sorted(rows.values(), key=lambda r: r["ede"].lower())
    sd.write_jsonl(OUT / "pairs.jsonl", out)
    print(json.dumps({"phrases": len(out), "with_vi": sum(bool(r["vi"]) for r in out),
                      "not_in_dictionary": sum(not r["in_dictionary"] for r in out),
                      "with_recording": sum(r["recordings"] > 0 for r in out)}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("cmd", choices=["emit", "build", "pairs"])
    parser.add_argument("--video")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--max-fdr", type=float, default=0.05, help="tỉ lệ clip sai ước lượng tối đa")
    args = parser.parse_args()
    {"emit": emit, "build": build, "pairs": pairs}[args.cmd](args)


if __name__ == "__main__":
    main()
