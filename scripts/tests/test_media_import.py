"""Tìm slide, ghép cặp chữ và chọn đoạn đọc của scripts/media_import.py. Không chạy OCR hay mô hình nghe."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import media_import as mi  # noqa: E402


def frames(*parts: tuple[int, int]):
    """(mức sáng nửa khung, số khung)."""
    for value, n in parts:
        for _ in range(n):
            f = np.zeros((mi.H, mi.W), np.int16)
            f[:, : mi.W // 2] = value
            yield f


def test_slides_split_where_the_picture_changes_and_settles():
    assert mi.find_slides(frames((50, 20), (200, 10))) == [(0.0, 10.0), (10.0, 15.0)]


def test_fade_belongs_to_no_slide_of_its_own():
    assert mi.find_slides(frames((50, 20), (90, 1), (130, 1), (170, 1), (200, 10))) == [(0.0, 11.5), (11.5, 16.5)]


def test_text_appearing_line_by_line_stays_one_slide():
    def build():
        f = np.zeros((mi.H, mi.W), np.int16)
        for row in range(6):
            f = f.copy()
            f[20 * row:20 * row + 20, 40:160] = 200
            for _ in range(6):
                yield f
    assert mi.find_slides(build()) == [(0.0, 18.0)]


class Words:
    """Chữ có trong danh sách là tiếng Ê Đê, còn lại là tiếng Việt."""
    ede = {"hjan", "adiê", "angin"}

    def score(self, text):
        words = text.lower().split()
        return sum(1 if w in self.ede else -1 for w in words) / max(1, len(words))

    def fix(self, text):
        return text


def line(text, x, y, at=None):
    return {"text": text, "at": at, "conf": 0.9, "x": x, "y": y, "h": 30}


def pairs(*lines):
    return [(p["ede"], p["vi"], p["pairing"]) for p in mi.pair_lines(list(lines), Words(), Words())]


def test_pairs_on_one_line():
    assert pairs(line("Adiê hjan: Trời mưa", 100, 50)) == [("Adiê hjan", "Trời mưa", "inline")]


def test_pairs_in_two_columns_and_on_two_lines():
    assert pairs(line("Hjan", 100, 50), line("Mưa", 500, 52), line("Angin", 100, 120), line("Gió", 500, 119)) == [
        ("Hjan", "Mưa", "columns"), ("Angin", "Gió", "columns")]
    assert pairs(line("Hjan", 100, 50), line("Mưa", 102, 90)) == [("Hjan", "Mưa", "stacked")]


def test_one_line_cut_into_two_boxes():
    left, right = {**line("Adiê hjan:", 100, 50), "w": 180}, {**line("Trời mưa", 295, 52), "w": 150}
    assert pairs(right, {**line("Hjan", 100, 120), "w": 80}, left) == [("Adiê hjan", "Trời mưa", "inline"), ("Hjan", "", "none")]
    far = {**line("Trời mưa", 600, 52), "w": 150}  # xa nhau là hai cột, không phải một dòng bị cắt
    assert pairs(left, far) == [("Adiê hjan", "Trời mưa", "columns")]


def test_word_starting_with_h_is_not_a_speaker():
    assert pairs(line("Hjan : Mưa", 100, 50)) == [("Hjan", "Mưa", "inline")]
    assert pairs(line("H'Bia: Mưa rồi", 100, 50)) == []


def test_correction_never_drops_a_word():
    slide = {"lines": [line("Adiê hjan: Tri đang mưa", 100, 50)], "vi_text": "Adiê hjan: Trời mưa"}
    assert mi.collect_items([slide], Words(), Words())[0]["vi"] == "Tri đang mưa"


def test_meaning_on_the_same_line_wins():
    title = {"lines": [line("HJAN", 100, 50), line("CHỦ ĐỀ", 100, 90)], "vi_text": ""}
    words = {"lines": [line("Hjan : Mưa", 100, 50)], "vi_text": ""}
    (item,) = mi.collect_items([title, words], Words(), Words())
    assert (item["ede"], item["vi"], item["slide"], item["slides"]) == ("Hjan", "Mưa", 1, [0, 1])


def test_unclear_layout_leaves_the_meaning_empty():
    assert pairs(line("Hjan", 100, 50), line("Mưa", 700, 400)) == [("Hjan", "", "none")]


def test_one_stretch_of_audio_goes_to_one_phrase():
    keys = ["adiehjan", "hjan", "angin"]
    hits = [(0, 10, 40, -0.5), (1, 25, 40, -0.1), (1, 80, 95, -0.3), (1, 120, 130, -1.5), (2, 200, 230, -2.5)]
    assert mi.choose_hits(hits, keys) == [(0, 10, 40, -0.5), (1, 80, 95, -0.3)]


def test_peaks_and_speech_regions():
    audio = np.zeros(4 * mi.sd.SR, np.int16)
    audio[mi.sd.SR:2 * mi.sd.SR] = (8000 * np.sin(np.arange(mi.sd.SR) / 5)).astype(np.int16)
    p = mi.peaks(audio)
    assert len(p) == 4 * mi.PEAK_HZ and p[:mi.PEAK_HZ].max() == 0 and p.max() == 255
    (a, b), = mi.speech_regions(audio)
    assert abs(a - 0.92) < 0.05 and abs(b - 2.08) < 0.05
