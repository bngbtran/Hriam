#!/usr/bin/env python3
"""Căn chữ trên slide vào audio (forced alignment) cho video bài giảng tiếng Ê Đê.

    python scripts/speech_align.py                      # mọi video đã có cues.jsonl và audio16k.wav
    python scripts/speech_align.py --video WL7wxZxDf9k --force

Bài giảng PowerPoint thường hiện cả slide rồi giáo viên đọc lần lượt từng dòng trong 10–60 giây, nên hình
ảnh không cho biết dòng nào ứng với giây nào. Script này tìm vị trí từng dòng trong audio của slide đó:

- Mỗi dòng "Ê Đê : Việt" thành hai đơn vị (phần Ê Đê, phần Việt), theo thứ tự trên slide.
- Chữ được bỏ dấu (a–z) để dùng mô hình căn chữ–âm đa ngôn ngữ MMS (wav2vec2, 1130 ngôn ngữ, CTC).
- Giữa các đơn vị là trạng thái "lời ngoài slide" (giáo viên giải thích thêm), không bị phạt.
- Đơn vị nào giáo viên không đọc thì được bỏ qua với mức phạt alpha x số ký tự: một đơn vị chỉ được giữ khi
  khớp audio tốt hơn mức đó, tức độ lệch trung bình mỗi ký tự so với dự đoán tốt nhất của mô hình nhỏ hơn alpha.

Vào:  data/interim/speech/<id>/cues.jsonl, audio16k.wav (từ scripts/speech_dataset.py)
Ra:   data/interim/speech/<id>/aligned.jsonl, data/speech/clips_aligned/<id>/*.wav,
      data/speech/aligned_manifest.jsonl, data/speech/aligned_review.tsv
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import speech_dataset as sd  # noqa: E402

REPO = "MahmoudAshraf/mms-300m-1130-forced-aligner"
FRAME = 0.02  # wav2vec2: một khung 20 ms
STAR = -1
NEG = -1e9


def romanize(text: str) -> str:
    """Bỏ dấu, chỉ giữ a–z và dấu nháy: bộ ký tự của mô hình căn."""
    return re.sub(r"[^a-z']", "", sd.base_key(text.replace("’", "'").replace("‘", "'")))


@dataclass
class Unit:
    text: str
    lang: str  # ede | vi | unk
    line: int
    pair: str = ""  # phía bên kia của dòng: nghĩa tiếng Việt của phần Ê Đê, và ngược lại


def slide_units(lines: list[str], min_chars: int = 2) -> list[Unit]:
    units = []
    for i, line in enumerate(lines):
        ede, vi = sd.split_pair(line)
        if ede and vi:
            units += [Unit(ede, "ede", i, vi), Unit(vi, "vi", i, ede)]
        elif text := ede or vi:
            langs = {sd.token_lang(t) for t in text.split()}
            units.append(Unit(text, "vi" if vi else ("ede" if "ede" in langs else "unk"), i))
    return [u for u in units if len(romanize(u.text)) >= min_chars]


# ---------------------------------------------------------------- CTC Viterbi có trạng thái "lời ngoài slide"

def build_states(units: list[Unit], vocab: dict[str, int]):
    """Chuỗi trạng thái: STAR, [blank c1 blank c2 ... cn blank], STAR, [đơn vị 2], STAR, ..."""
    seq, unit_of = [STAR], [-1]
    for k, unit in enumerate(units):
        for ch in romanize(unit.text):
            seq += [0, vocab[ch]]
            unit_of += [k, k]
        seq.append(0)
        unit_of.append(k)
        seq.append(STAR)
        unit_of.append(-1)
    seq, unit_of = np.array(seq), np.array(unit_of)
    # được nhảy qua một blank khi hai ký tự kề nhau khác nhau (luật CTC), hoặc vào/ra STAR
    prev2 = np.concatenate([[NEG, NEG], seq[:-2]])
    allow2 = (seq != 0) & (prev2 != 0) & (prev2 != seq) & (np.arange(len(seq)) >= 2)
    stars = np.flatnonzero(seq == STAR)
    return seq, unit_of, allow2, stars


def viterbi(deficit: np.ndarray, units: list[Unit], vocab: dict[str, int], alpha: float) -> list[tuple]:
    """deficit[t, v] = logp(v) - max logp tại khung t (<= 0). Trả (đơn vị, khung đầu, khung cuối, điểm)
    cho các đơn vị được giữ; điểm là độ lệch trung bình mỗi khung trong đơn vị (gần 0 là khớp tốt)."""
    seq, unit_of, allow2, stars = build_states(units, vocab)
    T, S = deficit.shape[0], len(seq)
    emit_idx = np.where(seq == STAR, deficit.shape[1], seq)
    ext = np.concatenate([deficit, np.zeros((T, 1), deficit.dtype)], axis=1)
    penalty = np.array([alpha * len(romanize(u.text)) for u in units])
    back = np.zeros((T, S), np.uint8)
    score = np.full(S, NEG)
    score[0] = 0.0
    for t in range(1, T):
        a1 = np.concatenate([[NEG], score[:-1]])
        a2 = np.concatenate([[NEG, NEG], score[:-2]])
        a2[~allow2] = NEG
        cand = np.stack([score, a1, a2])
        best = cand.argmax(axis=0).astype(np.uint8)
        val = cand.max(axis=0)
        skip = score[stars[:-1]] - penalty  # bỏ qua cả đơn vị: STAR trước -> STAR sau
        better = skip > val[stars[1:]]
        val[stars[1:][better]] = skip[better]
        best[stars[1:][better]] = 3
        back[t] = best
        score = val + ext[t, emit_idx]
    # lần ngược từ STAR cuối
    star_pos = {s: i for i, s in enumerate(stars)}
    path = np.empty(T, np.int64)
    s = S - 1
    for t in range(T - 1, 0, -1):
        path[t] = s
        code = back[t, s]
        s = stars[star_pos[s] - 1] if code == 3 else s - int(code)
    path[0] = s
    out = []
    for k in range(len(units)):
        # chỉ tính khung có ký tự: blank đầu/cuối đơn vị có thể lan sang khoảng lặng xung quanh
        frames = np.flatnonzero((unit_of[path] == k) & (seq[path] > 0))
        if len(frames):
            values = ext[frames, emit_idx[path[frames]]]
            out.append((k, int(frames[0]), int(frames[-1]) + 1, round(float(values.mean()), 3)))
    return out


# ---------------------------------------------------------------- mô hình

class Aligner:
    def __init__(self):
        from huggingface_hub import hf_hub_download  # noqa: PLC0415
        from transformers import AutoFeatureExtractor, Wav2Vec2ForCTC  # noqa: PLC0415
        self.model = Wav2Vec2ForCTC.from_pretrained(REPO).eval()
        self.fe = AutoFeatureExtractor.from_pretrained(REPO)
        self.vocab = json.loads(Path(hf_hub_download(REPO, "vocab.json")).read_text(encoding="utf-8"))

    def deficit(self, audio: np.ndarray, chunk_s: float = 20.0) -> np.ndarray:
        """Log-xác suất mỗi ký tự theo khung 20 ms, trừ đi giá trị lớn nhất của khung."""
        import torch  # noqa: PLC0415
        x = audio.astype(np.float32) / 32768.0
        step = int(chunk_s * sd.SR)
        parts = []
        with torch.inference_mode():
            for i in range(0, len(x), step):
                piece = x[i:i + step]
                if len(piece) < 400:
                    continue
                inputs = self.fe(piece, sampling_rate=sd.SR, return_tensors="pt")
                logp = torch.log_softmax(self.model(inputs.input_values).logits[0], dim=-1).numpy()
                parts.append(logp)
        logp = np.concatenate(parts) if parts else np.zeros((0, len(self.vocab)), np.float32)
        return logp - logp.max(axis=1, keepdims=True)


# ---------------------------------------------------------------- chạy cho từng video

def align_video(vid: str, aligner: Aligner, vocab_fix: sd.EdeVocab, args) -> list[dict] | None:
    import soundfile as sf  # noqa: PLC0415
    work = sd.INTERIM / vid
    out_path = work / "aligned.jsonl"
    if out_path.exists() and not args.force:
        return sd.read_jsonl(out_path)
    cues = sd.read_jsonl(work / "cues.jsonl")
    wav = work / "audio16k.wav"
    if not cues or not wav.exists():
        print(f"  {vid}: chưa có cues.jsonl hoặc audio16k.wav, chạy speech_dataset.py ocr và segment trước")
        return None
    audio, sr = sf.read(wav, dtype="int16")
    energy = sd.frame_energy(audio)
    clip_dir = sd.OUT / "clips_aligned" / vid
    clip_dir.mkdir(parents=True, exist_ok=True)
    for old in clip_dir.glob("*.wav"):
        old.unlink()
    rows, n_units = [], 0
    for ci, cue in enumerate(cues):
        if cue["conf"] < args.min_conf:
            continue
        units = slide_units(cue.get("lines") or [cue["text"]])
        n_units += len(units)
        if not units:
            continue
        a, b = int(cue["start"] * sr), int(min(len(audio), cue["end"] * sr))
        deficit = aligner.deficit(audio[a:b])
        if len(deficit) < 2:
            continue
        for k, f0, f1, score in viterbi(deficit, units, aligner.vocab, args.alpha):
            unit = units[k]
            start = sd.refine(energy, cue["start"] + f0 * FRAME - 0.08, window=0.15)
            end = sd.refine(energy, cue["start"] + f1 * FRAME + 0.08, window=0.15)
            if end - start < 0.25:
                continue
            clip_id = f"{vid}_a{len(rows):04d}"
            path = clip_dir / f"{clip_id}.wav"
            sf.write(path, audio[int(start * sr): int(end * sr)], sr, subtype="PCM_16")
            text = vocab_fix.fix(unit.text) if unit.lang == "ede" else unit.text
            pair = vocab_fix.fix(unit.pair) if unit.lang == "vi" and unit.pair else unit.pair
            rows.append({"id": clip_id, "video_id": vid, "start": start, "end": end,
                         "duration": round(end - start, 2), "audio": sd.short(path).replace("\\", "/"),
                         "lang": unit.lang, "text": text, "ocr_text": unit.text, "pair": pair,
                         "slide": ci, "line": unit.line, "fa_score": score, "frame": cue.get("frame")})
    sd.write_jsonl(out_path, rows)
    by_lang = {lang: sum(r["lang"] == lang for r in rows) for lang in ("ede", "vi", "unk")}
    print(f"  {vid}: căn được {len(rows)}/{n_units} đơn vị (ede {by_lang['ede']}, vi {by_lang['vi']}, "
          f"khác {by_lang['unk']}), {sum(r['duration'] for r in rows) / 60:.1f} phút")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--video", help="chỉ xử lý video có ID này")
    parser.add_argument("--force", action="store_true", help="làm lại dù đã có aligned.jsonl")
    parser.add_argument("--alpha", type=float, default=1.5,
                        help="mức phạt bỏ qua mỗi ký tự: lớn hơn thì giữ nhiều đơn vị hơn nhưng dễ căn sai")
    parser.add_argument("--min-conf", type=float, default=0.5, help="bỏ slide có độ tin cậy OCR thấp hơn")
    args = parser.parse_args()
    aligner, vocab_fix = Aligner(), sd.EdeVocab.load()
    rows = []
    for vid in sd.video_ids(args.video):
        rows += align_video(vid, aligner, vocab_fix, args) or []
    if args.video:
        rows = [r for v in sd.video_ids(None) for r in sd.read_jsonl(sd.INTERIM / v / "aligned.jsonl")]
    sd.write_jsonl(sd.OUT / "aligned_manifest.jsonl", rows)
    cols = ["id", "lang", "fa_score", "audio", "frame", "text", "pair"]
    lines = ["\t".join(cols)] + ["\t".join(str(r[c] or "").replace("\t", " ") for c in cols)
                                 for r in rows if r["lang"] == "ede"]
    (sd.OUT / "aligned_review.tsv").write_text("﻿" + "\n".join(lines) + "\n", encoding="utf-8")
    ede = [r for r in rows if r["lang"] == "ede"]
    print(f"\nTổng: {len(rows)} clip đã căn, trong đó Ê Đê {len(ede)} clip, "
          f"{sum(r['duration'] for r in ede) / 60:.1f} phút. Bảng duyệt: {sd.short(sd.OUT / 'aligned_review.tsv')}")


if __name__ == "__main__":
    main()
