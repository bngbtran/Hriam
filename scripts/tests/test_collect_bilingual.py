"""Test bước gom câu song ngữ và kiểm tra file data/raw/song_ngu đã commit. Không cần mạng."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
import collect_bilingual as cb  # noqa: E402
import collect_ededic as ed  # noqa: E402
from app.core.ede_alphabet import invalid_chars  # noqa: E402

ROWS = cb.read_tsv(cb.OUTPUT)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("hě", "hĕ"), ("mô̌", "mô̆"), ("mơ̌ng", "mơ̆ng"), ("lač  jăk", "lač jăk"), ("m’ak", "m'ak")],
)
def test_normalize_ede(text, expected):
    assert cb.normalize_ede(text) == expected


def test_ede_key_keeps_letter_marks():
    assert cb.ede_key("Mơ̆ng, ƀuôn!") == "mơ̆ng ƀuôn"
    assert cb.ede_key("mô̆") != cb.ede_key("mô")


def test_wiki_examples_clean_markup_and_fix_swapped_pages():
    row, = cb.wiki_examples("êdeh", 7, "{{ux|rad|[[mgăt êdeh|mgăt '''êdeh''']]|người lái '''xe'''}}")
    assert (row["ede"], row["vi"]) == ("mgăt êdeh", "người lái xe")
    assert row["vi_tri"].endswith("oldid=7")
    row, = cb.wiki_examples("mdjiê", 1, "{{ux|rad|'''Giết '''giặc|'''Mdjiê '''roh}}")
    assert (row["ede"], row["vi"]) == ("Mdjiê roh", "Giết giặc")
    assert cb.wiki_examples("Ŏ", 1, "{{ux|rad|NG'''Ŏ'''|BẮC}}") == []


def test_select_drops_known_invalid_and_held_out():
    pairs = [("Kâo huă", "Tôi ăn"), ("kâo huă.", "Tôi ăn cơm"), ("Ti nao?", "Đi đâu?"),
             ("fim", "phim"), ("Amĭ kâo", "Mẹ tôi"), ("Ama", "")]
    kept, dropped = cb.select([{"ede": e, "vi": v} for e, v in pairs], {cb.ede_key("Ti nao")}, {"mẹ tôi"})
    assert [r["ede"] for r in kept] == ["Kâo huă"]
    assert kept[0]["trang_thai"] == cb.PENDING
    assert sorted(dropped.values()) == [1, 2, 2]


def test_committed_pairs_are_valid_unique_and_sourced():
    keys = [cb.ede_key(r["ede"]) for r in ROWS]
    assert len(ROWS) >= 2000
    assert {r["tin_cay"] for r in ROWS} == {"cao", "vua", "thap"}
    assert len(set(keys)) == len(keys)
    assert not set(keys) & cb.known_ede()
    assert [r["ma"] for r in ROWS if invalid_chars(r["ede"]) or not all(r[f] for f in cb.FIELDS)] == []


def test_sample_comes_from_the_pairs():
    sample = cb.read_tsv(cb.SAMPLE)
    assert len(sample) == 100
    assert {r["ma"] for r in sample} <= {r["ma"] for r in ROWS}
    assert {r["dung_sai"] for r in sample} <= {"dung", "sai", "chua_ro"}
    assert sum(r["dung_sai"] == "sai" for r in sample) <= 5
    assert all(r["nguoi_doc"] for r in sample)


def test_rejected_source_is_marked():
    assert {r["nguon"] for r in ROWS if r["trang_thai"] == cb.REJECTED} == {cb.YPHIC}
    assert sum(r["trang_thai"] != cb.REJECTED for r in ROWS) >= 2000


def test_rerun_refuses_to_overwrite_reviewed_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "OUTPUT", tmp_path / "a.tsv")
    monkeypatch.setattr(cb, "SAMPLE", tmp_path / "b.tsv")
    monkeypatch.setattr(sys, "argv", ["x"])
    assert not cb.reviewed()
    cb.write_tsv(cb.OUTPUT, cb.FIELDS, [dict.fromkeys(cb.FIELDS, "x")])
    with pytest.raises(SystemExit, match="đã có người duyệt"):
        cb.main()


def test_every_table_is_used():
    used = {r["nguon"] for r in ROWS}
    assert {source for _, source, _, _ in cb.TABLES} <= used


def test_ededic_parse_and_swap():
    item = '<div class="edechimuc"><p class="ev">ak</p><p class="evvde">{}</p><p class="evvdv">{}</p></div>'
    page = item.format("Jŭ msĕ si <b>ak</b>", "Đen như quạ") + item.format("Con biết lỗi rồi", "Kâo thâo klei soh")
    assert ed.examples(ed.parse(page)) == [
        {"ede": "Jŭ msĕ si ak", "vi": "Đen như quạ", "vi_tri": "mục từ ak"},
        {"ede": "Kâo thâo klei soh", "vi": "Con biết lỗi rồi", "vi_tri": "mục từ ak"},
    ]


@pytest.mark.parametrize(("ede", "vi"), [("Ao kô̆", "Áo trắng"), ("Sa (dua) čô anak", "Một đứa con"), ("Kâo huă êsei", "")])
def test_ededic_skips_short_or_unclear_examples(ede, vi):
    assert ed.examples([{"ev": ["x"], "de": [ede], "dv": [vi], "de2": [], "dv2": []}]) == []


def test_ededic_keeps_n_tilde_as_ede():
    assert not ed.is_vietnamese("Ñu dôk mñê")
    assert ed.is_vietnamese("Nó kêu")
