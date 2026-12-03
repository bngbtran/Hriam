"""Nghe tiếng Ê Đê bằng mô hình CTC đa ngữ MMS (chữ a–z), dùng chung cho dựng dữ liệu và cho backend.

Chưa có mô hình nhận dạng riêng cho tiếng Ê Đê, nên không ghi lại được câu bất kỳ. Hai việc làm được:
- spot: tìm các lần một cụm đã biết được đọc trong một đoạn audio dài (dựng dữ liệu train).
- rank: nghe một câu ngắn, xếp hạng các câu trong danh sách cho trước theo mức khớp (nhận dạng trong danh sách).
"""
from __future__ import annotations

import json
import re
import unicodedata

import numpy as np

REPO = "MahmoudAshraf/mms-300m-1130-forced-aligner"  # CC-BY-NC-4.0
SR = 16000
FRAME = 0.02  # giây mỗi khung
BLANK = 0
LENGTH_BONUS = 2.0  # chọn bằng scripts/asr_eval.py
VOCAB = {"<blank>": 0, "<pad>": 1, "</s>": 2, "<unk>": 3} | {c: i for i, c in enumerate("aienoutsrmkldghybpwcvjzf'qx", 4)}


def romanize(text: str) -> str:
    """Bỏ dấu, chỉ giữ a–z: 'Ƀơ̆ng huă' -> 'bonghua'."""
    nfd = unicodedata.normalize("NFD", text.lower().replace("đ", "d").replace("ƀ", "b"))
    return re.sub("[^a-z]", "", nfd)


def encode(text: str) -> list[int]:
    return [VOCAB[c] for c in romanize(text)]


def with_silence(audio: np.ndarray, seconds: float = 0.4) -> np.ndarray:
    """Thêm khoảng lặng hai đầu: câu sát mép file thì mô hình hay bỏ mất âm đầu và âm cuối."""
    pad = np.zeros(int(seconds * SR), np.float32)
    return np.concatenate([pad, audio, pad])


CHUNK = 20.0  # giây mỗi lần đưa vào mô hình


def full_length(frames: np.ndarray, seconds: float) -> np.ndarray:
    """Thêm khung cho đủ seconds / FRAME: mô hình trả thiếu một khung mỗi lần chạy (20 giây ra 999 khung). Không bù thì mốc thời
    gian trôi sớm dần, 60 ms mỗi phút, và mẫu cắt từ cuối video dài lệch hơn một giây."""
    missing = round(seconds / FRAME) - len(frames)
    return np.concatenate([frames, np.repeat(frames[-1:], missing, axis=0)]) if missing > 0 and len(frames) else frames


def restore_time(emissions: np.ndarray, seconds: float) -> np.ndarray:
    """Sửa emissions.npy đã lưu trước khi có full_length: bù khung thiếu ở cuối từng đoạn 20 giây."""
    whole, per_chunk = int(seconds // CHUNK), round(CHUNK / FRAME)
    if not whole or len(emissions) > round(seconds / FRAME) - whole:  # đã đủ khung
        return emissions
    short = per_chunk - 1
    parts = [full_length(emissions[i * short:(i + 1) * short], CHUNK) for i in range(whole)]
    return np.concatenate([*parts, emissions[whole * short:]])


class Listener:
    """Mô hình CTC: audio 16 kHz -> log-xác suất từng ký tự mỗi 20 ms."""

    def __init__(self, repo: str = REPO):
        from pathlib import Path

        from huggingface_hub import hf_hub_download
        from transformers import AutoFeatureExtractor, Wav2Vec2ForCTC
        vocab = json.loads(Path(hf_hub_download(repo, "vocab.json")).read_text(encoding="utf-8"))
        if any(vocab.get(c) != i for c, i in VOCAB.items()):
            raise RuntimeError("Bộ ký tự của mô hình khác với VOCAB")
        self.model = Wav2Vec2ForCTC.from_pretrained(repo).eval()
        self.extractor = AutoFeatureExtractor.from_pretrained(repo)

    def logp(self, audio: np.ndarray, chunk_s: float = CHUNK) -> np.ndarray:
        """audio: float32 trong [-1, 1], 16 kHz, mono."""
        import torch
        parts, step = [], int(chunk_s * SR)
        with torch.inference_mode():
            for i in range(0, len(audio), step):
                piece = audio[i:i + step]
                if len(piece) < 400:
                    continue
                x = self.extractor(piece, sampling_rate=SR, return_tensors="pt").input_values
                parts.append(full_length(torch.log_softmax(self.model(x).logits[0], dim=-1).numpy(), len(piece) / SR))
        return np.concatenate(parts) if parts else np.zeros((0, len(VOCAB)), np.float32)


def spot(logp: np.ndarray, phrases: list[str], min_score: float = -3.0, frame_cost: float = 0.05,
         max_s_per_char: float = 0.35) -> list[tuple[int, int, int, float]]:
    """Mọi lần các cụm được đọc: [(thứ tự cụm, khung đầu, khung cuối, điểm mỗi ký tự)], không chồng nhau trong một cụm.

    Điểm là tổng (logp ký tự - logp lớn nhất của khung) chia cho số ký tự: 0 là khớp hoàn hảo. frame_cost phạt mỗi
    khung nằm trong cụm, để cụm không bị kéo giãn qua khoảng lặng.
    """
    ids = [encode(p) for p in phrases]
    keep = [k for k, x in enumerate(ids) if x]
    if not keep or not len(logp):
        return []
    width = max(2 * len(ids[k]) - 1 for k in keep)
    seq = np.full((len(keep), width), BLANK)
    last = np.zeros(len(keep), int)
    for row, k in enumerate(keep):
        seq[row, 0:2 * len(ids[k]) - 1:2] = ids[k]
        last[row] = 2 * len(ids[k]) - 2
    is_char = np.arange(width) % 2 == 0
    # nhảy qua blank giữa hai ký tự khác nhau
    skip = np.zeros_like(seq, bool)
    skip[:, 2::2] = seq[:, 2::2] != seq[:, :-2:2]
    deficit = logp - logp.max(axis=1, keepdims=True) - frame_cost
    rows = np.arange(len(keep))
    score = np.full(seq.shape, -1e9)
    start = np.zeros(seq.shape, int)
    ends, begins = np.empty((len(logp), len(keep))), np.empty((len(logp), len(keep)), int)
    for t in range(len(logp)):
        one = np.concatenate([np.full((len(keep), 1), 0.0), score[:, :-1]], axis=1)  # cột 0: bắt đầu ở bất kỳ đâu
        one_start = np.concatenate([np.full((len(keep), 1), t), start[:, :-1]], axis=1)
        two = np.concatenate([np.full((len(keep), 2), -1e9), score[:, :-2]], axis=1) if width > 2 else np.full_like(score, -1e9)
        two = np.where(skip, two, -1e9)
        two_start = np.concatenate([np.zeros((len(keep), 2), int), start[:, :-2]], axis=1) if width > 2 else start
        cand = np.stack([score, one, two])
        best = cand.argmax(axis=0)
        score = np.take_along_axis(cand, best[None], 0)[0] + deficit[t][seq]
        start = np.take_along_axis(np.stack([start, one_start, two_start]), best[None], 0)[0]
        ends[t], begins[t] = score[rows, last], start[rows, last]
    assert is_char[0]
    found = []
    for row, k in enumerate(keep):
        n = len(ids[k])
        value = ends[:, row] / n
        taken = np.zeros(len(logp), bool)
        for t in np.argsort(-value):
            if value[t] < min_score:
                break
            a = begins[t, row]
            if taken[a:t + 1].any() or (t + 1 - a) * FRAME > 0.3 + n * max_s_per_char:
                continue
            taken[a:t + 1] = True
            found.append((k, int(a), int(t) + 1, round(float(value[t]), 3)))
    return sorted(found, key=lambda f: f[1])


def greedy(logp: np.ndarray) -> str:
    """Chữ a–z mô hình nghe được, chưa dùng từ điển."""
    ids = logp.argmax(axis=1)
    symbols = {i: c for c, i in VOCAB.items() if len(c) == 1 and c.isalpha()}
    return "".join(symbols.get(int(i), "") for i, prev in zip(ids, np.r_[-1, ids[:-1]]) if i != prev)


def rank(logp: np.ndarray, phrases: list[str], top: int = 5, shortlist: int = 3000,
         bonus: float = LENGTH_BONUS) -> list[tuple[int, float]]:
    """Xếp hạng các câu theo xác suất CTC của cả đoạn audio. Trả [(thứ tự câu, độ tin cậy 0–1 trong danh sách)].

    bonus: điểm thưởng mỗi ký tự. CTC coi ký tự không chắc là "blank" gần như miễn phí, nên không thưởng thì câu ngắn
    cụt luôn thắng câu đầy đủ.
    """
    import torch
    heard = greedy(logp)
    if not heard:
        return []
    coded = [(k, encode(p)) for k, p in enumerate(phrases)]
    coded = [(k, x) for k, x in coded if x and len(x) <= len(logp) // 2]
    if not coded:
        return []
    # lọc nhanh theo cặp ký tự chung và độ dài, rồi mới tính xác suất CTC
    grams = {heard[i:i + 2] for i in range(len(heard) - 1)} or {heard}
    def rough(item):
        text = romanize(phrases[item[0]])
        own = {text[i:i + 2] for i in range(len(text) - 1)} or {text}
        return 2 * len(own & grams) / (len(own) + len(grams)) - abs(len(text) - len(heard)) / max(len(text), len(heard))
    coded = sorted(coded, key=rough, reverse=True)[:shortlist]
    n = len(coded)
    lengths = torch.tensor([len(x) for _, x in coded])
    targets = torch.zeros(n, int(lengths.max()), dtype=torch.long)
    for i, (_, x) in enumerate(coded):
        targets[i, :len(x)] = torch.tensor(x)
    lp = torch.tensor(logp, dtype=torch.float32)[:, None].expand(-1, n, -1)
    loss = torch.nn.functional.ctc_loss(lp, targets, torch.full((n,), len(logp)), lengths, blank=BLANK, reduction="none")
    score = -loss.numpy() + bonus * lengths.numpy()
    prob = np.exp(score - score.max())
    prob /= prob.sum()
    order = np.argsort(-score)[:top]
    return [(coded[i][0], round(float(prob[i]), 3)) for i in order]
