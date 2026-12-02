"""Test dò cụm và xếp hạng câu bằng xác suất giả, không cần mô hình."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ede_ctc as c  # noqa: E402


def speak(text: str) -> np.ndarray:
    """Audio giả: mỗi ký tự 2 khung rồi 1 khung blank; dấu cách là 10 khung im lặng."""
    rows = []
    for ch in text:
        for symbol in ([c.BLANK] * 10 if ch == " " else [c.VOCAB[ch]] * 2 + [c.BLANK]):
            row = np.full(len(c.VOCAB), -9.0)
            row[symbol] = -0.01
            rows.append(row)
    return np.array(rows)


def test_romanize():
    assert c.romanize("Ƀơ̆ng huă, Đuê̆!") == "bonghuadue"


def test_spot_finds_every_repeat_and_ignores_absent_phrase():
    found = c.spot(speak("  hjan  mua  hjan  "), ["Hjan", "Adiê"])
    assert [k for k, *_ in found] == [0, 0]
    (_, a0, b0, s0), (_, a1, _, _) = found
    assert 20 <= a0 <= 21 and 30 <= b0 <= 31 and a1 > b0 and s0 > -0.3


def test_spot_does_not_stretch_over_silence():
    logp = np.concatenate([speak("hj"), np.repeat(speak(" "), 20, axis=0), speak("an")])
    assert c.spot(logp, ["hjan"]) == []


def test_spot_handles_double_letters():
    assert len(c.spot(speak(" kkuh "), ["kkuh"])) == 1


def test_rank_prefers_spoken_sentence():
    phrases = ["Kâo huă êsei", "Si anăn ih", "Ih nao ti"]
    ranked = c.rank(speak("siananih"), phrases)
    assert ranked[0][0] == 1 and ranked[0][1] > 0.9


@pytest.mark.parametrize("logp", [np.zeros((0, len(c.VOCAB))), speak("  ")])
def test_silence_gives_nothing(logp):
    assert c.rank(logp, ["Hjan"]) == []
    assert c.spot(logp, ["Hjan"]) == []


def test_threshold_is_loosest_that_keeps_false_hits_low():
    import speech_spot
    real, decoy = [-0.1, -0.2, -0.3, -0.5, -1.0, -1.5], [-0.9, -1.4]
    assert speech_spot.choose_threshold(real, decoy, 0.05) == (-0.5, 0.0)
    assert speech_spot.choose_threshold(real, decoy, 0.25) == (-1.0, 0.2)
