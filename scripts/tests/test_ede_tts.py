"""Test cách đọc chữ Ê Đê (scripts/ede_tts.py). Không cần mô hình TTS."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ede_tts as t  # noqa: E402


@pytest.mark.parametrize("word,reading", [
    ("Ama", "a-ma"),                      # tiền âm tiết mở
    ("Adiê", "a-điê"),                    # d -> đ (tiếng Việt không có /d/ thường)
    ("Kbâo", "cơ-bâu"),                   # cụm phụ âm đầu thêm "ơ"; âo -> âu
    ("mnuih", "mơ-nui"),                  # h cuối bỏ
    ("Hmư̆", "hơ-mư"),                    # ư̆ (ngắn) -> ư
    ("Mnơ̆ng", "mơ-nâng"),                # ơ̆ (ngắn) -> â
    ("Kĕč", "kech"),                      # k trước e; č cuối -> ch
    ("Čôñ", "chônh"),                     # č đầu -> ch; ñ cuối -> nh
    ("Wăng", "oăng"),                     # w -> o trước ă
    ("Anak", "a-nac"),                    # k cuối -> c
    ("Klei", "cơ-lei"),
    ("Hơ'ĕč", "hơ-ech"),                  # dấu nháy là ranh giới âm tiết
    ("Ê'đê", "ê-đê"),
    ("Ngih", "nghi"),                     # ng -> ngh trước i
])
def test_respell_word(word, reading):
    assert t.respell(word)[0] == reading


def test_respell_sentence_keeps_punctuation_and_numbers():
    display, tts = t.respell("Si anăn ih? Kâo mâo 8 čô.")
    assert display == "si a-năn i? câu mâu 8 chô."
    assert tts == "si a năn i, câu mâu 8 chô"


def test_tts_string_only_uses_model_alphabet():
    allowed = set(" '-2_abcdeghiklmnopqrstuvxyàáâãèéêìíòóôõùúýăđĩũơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ–,")
    _, tts = t.respell("Ƀuăn lă bi mtuôm hăng ih, Jih wăng ñu dlông kyâo hjan")
    assert set(tts) <= allowed, set(tts) - allowed
