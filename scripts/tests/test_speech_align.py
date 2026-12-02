"""Test thuật toán căn chữ–âm (scripts/speech_align.py) bằng ma trận xác suất giả, không cần mô hình."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import speech_align as sa  # noqa: E402

VOCAB = {"<blank>": 0, "a": 1, "b": 2, "h": 3, "j": 4, "m": 5, "n": 6, "u": 7, "w": 8, "x": 9}


def fake_deficit(spoken: str, total: int) -> np.ndarray:
    """Audio giả: mỗi ký tự trong `spoken` chiếm 2 khung, cách nhau 1 khung blank, phần còn lại là blank.
    Ký tự 'x' đại diện cho lời ngoài slide (một âm không có trong chữ cần căn)."""
    logp = np.full((total, len(VOCAB)), -10.0)
    logp[:, 0] = 0.0
    t = 5
    for ch in spoken:
        if ch == " ":
            t += 6
            continue
        logp[t:t + 2, :] = -10.0
        logp[t:t + 2, VOCAB[ch]] = 0.0
        t += 3
    return logp - logp.max(axis=1, keepdims=True)


def test_romanize_strips_marks():
    assert sa.romanize("Kĕč ƀăng, Mưa!") == "kecbangmua"
    assert sa.romanize("Hơ’ĕč") == "ho'ec"


def test_slide_units_split_pairs_in_reading_order():
    units = sa.slide_units(["Hjan : Mưa", "Boh blŭ"])
    assert [(u.text, u.lang, u.line) for u in units] == [("Hjan", "ede", 0), ("Mưa", "vi", 0), ("Boh blŭ", "ede", 1)]
    assert units[0].pair == "Mưa"


def test_viterbi_aligns_spoken_units_in_order():
    units = [sa.Unit("hjan", "ede", 0), sa.Unit("mua", "vi", 0)]
    deficit = fake_deficit("hjan  mua", 60)
    out = sa.viterbi(deficit, units, VOCAB, alpha=1.5)
    assert [k for k, *_ in out] == [0, 1]
    (_, a0, b0, s0), (_, a1, b1, s1) = out
    assert 5 <= a0 < b0 <= 18 and b0 <= a1 and b1 <= 40
    assert s0 > -1 and s1 > -1


def test_viterbi_skips_unit_that_is_not_spoken_and_absorbs_extra_speech():
    units = [sa.Unit("hjan", "ede", 0), sa.Unit("bawu", "vi", 0), sa.Unit("mua", "vi", 1)]
    deficit = fake_deficit("hjan xxxxxx mua", 90)  # "bawu" không được đọc; "xxxxxx" là lời giải thích thêm
    out = sa.viterbi(deficit, units, VOCAB, alpha=1.5)
    assert [k for k, *_ in out] == [0, 2]


def test_viterbi_drops_everything_when_audio_is_unrelated():
    units = [sa.Unit("hjan", "ede", 0)]
    assert sa.viterbi(fake_deficit("xxxx xxxx", 50), units, VOCAB, alpha=1.5) == []
