"""Bộ câu kiểm thử trợ lý và cách chấm."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import assistant_eval as ev  # noqa: E402

CASE = {"id": "X-1", "nhom": "dong_am", "luot": ["ba mua heo"], "loai": ["translate"], "can_dich": ["ba mua heo"],
        "chieu": "vi-ede", "nghia": [{"tu": "ba", "thu": 1, "la": ["bố"]}], "hoi_lai": False, "nguoi_doc": None}
GOT = {"route": "translate", "type": "translate", "term": "Ba mua heo.", "source": "vi", "router": "llm-v2", "ms": 5,
       "answer": "Ama blei ŭn", "senses": []}


def forms(_word, meanings):
    return {"bố": {"Ama"}, "số 3": {"Tlâo"}, "mất": {"Lŭč"}}.get(meanings[0], set())


def test_file_is_complete_and_valid():
    cases = ev.read_cases()
    assert ev.problems(cases) == []
    size = {g: sum(c["nhom"] == g for c in cases) for g in ev.GROUPS}
    assert len(cases) >= 200
    assert size["mau"] >= 28 and size["dong_nghia"] >= 80 and size["dong_am"] >= 60
    assert size["nhieu_luot"] >= 30 and size["khac"] >= 30 and size["kiem_tra_20"] == 20


def test_questions_are_never_in_training_data():
    train = {ev.fold_vi(json.loads(line)["vi"]).strip(" .?!") for name in ("dataset", "dataset_noi")
             for line in (ROOT / "data" / name / "train.jsonl").read_text(encoding="utf-8").splitlines()}
    asked = {ev.fold_vi(t).strip(" .?!") for c in ev.read_cases() for t in c["luot"] if len(t.split()) >= 4}
    assert not asked & train


def test_right_answer_passes():
    assert ev.passed(ev.score(CASE, GOT, forms))


@pytest.mark.parametrize("change, check", [
    ({"type": "general"}, "loai"), ({"term": "mua heo"}, "can_dich"), ({"source": "ede"}, "chieu"),
    ({"route": "clarify"}, "hoi_lai"), ({"answer": "Tlâo blei ŭn"}, "nghia"),
    ({"senses": [{"word": "ba", "nth": 0, "picked": ["Tlâo"], "offered": ["Tlâo", "Ama"]}]}, "nghia"),
])
def test_each_mistake_is_caught(change, check):
    marks = ev.score(CASE, {**GOT, **change}, forms)
    assert marks[check] is False and not ev.passed(marks)


def test_meaning_rules():
    def mark(nghia, answer):
        return ev.score({**CASE, "nghia": [nghia]}, {**GOT, "answer": answer}, forms)["nghia"]
    assert mark({"tu": "mất", "thu": 1, "la": ["mất"]}, "Kâo luč êdeh") is True  # máy dịch viết thiếu dấu á
    assert mark({"tu": "ba", "thu": 1, "la": ["bố"]}, "Amai kâo") is False  # chỉ khớp cả từ
    assert mark({"tu": "bầm", "thu": 1, "khong_la": ["bố"]}, "Ama kâo") is False
    assert mark({"tu": "x", "thu": 1, "la": ["từ điển chưa có"]}, "gì đó") is None
