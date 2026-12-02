"""Test cách đọc chữ Ê Đê (scripts/ede_tts.py). Không cần mô hình TTS."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ede_tts as t  # noqa: E402


@pytest.mark.parametrize("word,reading", [
    # cột "Cách đọc" của giáo viên, video a13pF11Y6rY giây 100
    ("Ama", "a-ma"), ("Amiêt", "a-miêt"), ("Awa", "a-wa"), ("Aprŏng", "a-pơ-rong"), ("Ayŏng", "a-dong"),
    ("Amai", "a-mai"), ("Adei", "a-dei"), ("Aê", "ây"), ("Amuôn", "a-muôn"), ("Anak", "a-nak"),
    # suy ra theo cùng quy tắc
    ("Kbâo", "cơ-bâu"), ("mnuih", "mơ-nui"), ("Hmư̆", "hơ-mư"), ("Kĕč", "kech"), ("Hơ'ĕč", "hơ-ech"), ("Ngih", "nghi"),
])
def test_respell_word(word, reading):
    assert t.respell(word) == reading


def test_respell_sentence_keeps_punctuation_and_numbers():
    assert t.respell("Si anăn ih? Kâo mâo 8 čô.") == "si a-năn i? câu mâu 8 chô."


def test_prepare_writes_only_what_the_model_can_read():
    bahnar = set("ơnhikagtmolăbeuspr̆ưd'ôđĕyêjcŏwâŭĭ ")
    assert t.prepare("Ƀuôn, 8 čô ñu!", bahnar) == "b̆uôn sa păn c̆ô n̆u"
    assert t.prepare("čô", bahnar | {"č"}) == "čô"
    assert t.prepare("?!", bahnar) == ""
