"""Tra "chó" khi từ điển ghi "Con chó", và "con lợn" khi từ điển chỉ ghi "lợn": trợ lý, tab Dịch và tab Từ điển."""
from __future__ import annotations

import json

import pytest

from app.core.db import SessionLocal
from app.services.lexicon import term_index, without_classifier
from app.services.seed import import_dictionary

WORDS = [("Asâo", "Con chó"), ("Miêu", "Con mèo"), ("Mnŭ", "Con gà"), ("Kbao", "Con trâu"), ("Mdô̆", "Cái ghế"),
         ("Awak", "Cái thìa"), ("Ŭn", "Lợn (heo)"), ("Kiă", "Chăn"), ("Abăn", "Cái chăn (mền)"),
         ("Dam", "Con trai (từ dùng gọi con trai)")]


@pytest.fixture(autouse=True)
def dictionary(tmp_path):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"entries": [{"id": f"e{i}", "book_page": 1, "headword": w, "senses": [{"gloss_vi": g}]}
                                            for i, (w, g) in enumerate(WORDS)]}), encoding="utf-8")
    with SessionLocal() as db:
        import_dictionary(db, path)
        db.commit()
    term_index.invalidate()


def ask(client, question):
    return client.post("/api/v1/assistant/ask", json={"question": question}).json()["data"]


def test_without_classifier():
    assert [without_classifier(k) for k in ("con chó", "cái khay đựng chén bát", "chó", "con", "người già", "con trai")] == [
        "chó", "khay đựng chén bát", "", "", "", ""]


@pytest.mark.parametrize(("word", "ede"), [("chó", "Asâo"), ("mèo", "Miêu"), ("gà", "Mnŭ"), ("trâu", "Kbao"),
                                           ("ghế", "Mdô̆"), ("thìa", "Awak"), ("con lợn", "Ŭn"), ("con chó", "Asâo")])
def test_assistant_finds_words_with_or_without_classifier(client, word, ede):
    d = ask(client, f"{word} tiếng Ê Đê là gì")
    assert d["route"] == "lookup" and [e["ede"] for e in d["entries"]] == [ede]


def test_word_with_two_meanings_gives_both(client):
    d = ask(client, "chăn tiếng Ê Đê là gì")
    assert {e["ede"] for e in d["entries"]} | {e["ede"] for o in d.get("options") or [] for e in o["entries"]} >= {"Kiă", "Abăn"}


def test_classifier_is_kept_when_dropping_it_changes_the_meaning(client):
    assert ask(client, "trai tiếng Ê Đê là gì")["entries"] == []


def test_translate_tab(client):
    for text, ede in (("chó", "Asâo"), ("con lợn", "Ŭn"), ("ghế", "Mdô̆")):
        d = client.post("/api/v1/translations", json={"text": text, "source_language": "vi"}).json()["data"]
        assert (d["translated_text"], d["translation_status"]) == (ede, "dictionary_approved"), d


def test_dictionary_tab(client):
    def found(q):
        return [e["canonical_form"] for e in client.get("/api/v1/lexicon/search", params={"q": q, "lang": "vi"}).json()["data"]]
    assert "Asâo" in found("chó") and "Ŭn" in found("con lợn") and {"Kiă", "Abăn"} <= set(found("chăn"))
