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
    real, decoy = [-0.1, -0.2, -0.3, -0.5, -1.0, -1.5], [-0.9, -1.4] * speech_spot.DECOYS
    assert speech_spot.choose_threshold(real, decoy, 0.05) == (-0.5, 0.0)
    assert speech_spot.choose_threshold(real, decoy, 0.25) == (-1.0, 0.2)


def test_rank_does_not_prefer_a_truncated_phrase():
    """Ký tự không chắc (blank gần bằng chữ) không được làm câu ngắn thắng câu đầy đủ."""
    logp = speak("hjanhlim")
    logp[12:, c.BLANK] = np.maximum(logp[12:, c.BLANK], -0.9)
    assert c.rank(logp, ["Hjan", "Hjan hlĭm"])[0][0] == 1


def test_phrases_that_are_not_read_as_written_are_skipped():
    import speech_spot
    slide = {"pairs": [{"ede": e} for e in ("Kâo 18 thŭn", "Y Moan/Bình", "Hjan hlĭm", "Êa")]}
    assert [p["ede"] for p in speech_spot.slide_phrases(slide).values()] == ["Hjan hlĭm"]


def test_vietnamese_is_taken_from_the_engine_that_reads_it_well():
    import speech_spot
    slide = "Ya bruă knuă ih mă? Bạn làm công việc gì? Kâo adôk nao sang hră"
    assert speech_spot.better_vietnamese("Bn làm công vic gì?", slide) == "Bạn làm công việc gì?"
    assert speech_spot.better_vietnamese("Mưa đá", slide) == "Mưa đá"


def test_frame_index_stays_on_the_clock():
    """Mô hình trả 999 khung cho 20 giây: khung phải được bù ở cuối từng đoạn, không dồn về cuối video."""
    seconds = 50.0
    saved = np.concatenate([np.full((999, 2), k) for k in (0, 1)] + [np.full((499, 2), 2)])
    fixed = c.restore_time(saved, seconds)
    assert [fixed[int(t / c.FRAME), 0] for t in (19.9, 20.0, 39.9, 40.0)] == [0, 1, 1, 2]
    assert len(c.restore_time(fixed, seconds)) == len(fixed)  # chạy lại không bù thêm lần nữa
    assert len(c.full_length(np.zeros((999, 2)), 20.0)) == 1000
