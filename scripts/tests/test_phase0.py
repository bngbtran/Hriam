"""Test Phase 0: bảng chữ, phép đo, và kiểm tra MMS có đối chứng. Không cần mạng."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
import check_mms  # noqa: E402
import compare_ocr  # noqa: E402
from app.core.ede_alphabet import SPECIAL, graphemes, invalid_chars, is_valid_ede  # noqa: E402
from text_metrics import align, recall  # noqa: E402


def test_graphemes_keep_combining_breve():
    assert graphemes("mơ̆ng") == ["m", "ơ̆", "n", "g"]


@pytest.mark.parametrize("text", ["Kâo čiăng huă êsei", "Hơ'êč hmưi", "Ƀuôn prŏng", "hmư̆!"])
def test_valid_ede(text):
    assert is_valid_ede(text)


@pytest.mark.parametrize(
    ("text", "bad"),
    [("Trời mưa", ["ờ"]), ("fim", ["f"]), ("xin", ["x"]), ("kâo 8", ["8"]), ("ɓuôn", ["ɓ"])],
)
def test_invalid_ede(text, bad):
    assert invalid_chars(text) == bad
    assert not is_valid_ede(text)


@pytest.mark.parametrize("text", ["", "  ", "?!"])
def test_empty_is_invalid(text):
    assert not is_valid_ede(text)


def test_align_and_special_recall():
    ref, hyp = graphemes("kĕč"), graphemes("kêč")
    assert align(ref, hyp) == (1, [True, False, True])
    assert recall(ref, hyp, SPECIAL) == (1, 2)


def test_ocr_lines_follow_reading_order():
    boxes = [(200.0, 51.0, 20.0, "Mưa"), (10.0, 50.0, 20.0, "Hjan :"), (10.0, 100.0, 20.0, "Ama")]
    assert compare_ocr.join_lines(boxes) == "Hjan : Mưa\nAma"


def test_availability_uses_controls():
    assert check_mms.availability("rad", probe=lambda url: "vie" in url) == {"tts": False, "asr": False}


@pytest.mark.parametrize("always", [True, False])
def test_availability_refuses_when_controls_fail(always):
    with pytest.raises(RuntimeError):
        check_mms.availability("rad", probe=lambda url: always)


def test_missing_letters_counts_combining_marks():
    vocab = dict.fromkeys("aăâbcdđeĕêghiĭjklmnoŏôơprstuŭưwy̆", 1)
    assert check_mms.missing_letters(vocab) == ["ƀ", "č", "ñ"]


def test_rewrite_only_changes_what_model_lacks():
    assert check_mms.rewrite("Čiăng ñu", "cmo-script_latin") == "chiăng nhu"
    assert check_mms.rewrite("Čiăng", "vie") == "čiăng"


@pytest.mark.parametrize(
    ("raw", "fixed"), [("Thǔn", "Thŭn"), ("ħhǔk", "ƀhŭk"), ("kčŏk", "kčŏk"), ("mơ̌ng", "mơ̆ng")]
)
def test_caron_to_breve_keeps_real_caron_on_c(raw, fixed):
    assert compare_ocr.caron_to_breve(raw) == fixed
