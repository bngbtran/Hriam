"""Từ đồng âm trong trợ lý: đoán theo ngữ cảnh khi rõ, không rõ thì bắt người dùng chọn. LLM và máy dịch đều giả lập."""
from __future__ import annotations

import json
import uuid

import pytest

from app.core.db import SessionLocal
from app.core.text import search_key
from app.integrations.llm import Reply, llm
from app.integrations.mt import mt
from app.models import LexicalEntry, LexicalSense
from app.services import senses
from app.services.lexicon import term_index

from .conftest import make_user


@pytest.fixture(autouse=True)
def dictionary():
    with SessionLocal() as db:
        for form, meaning in (("Tlâo", "Ba"), ("Ama", "Bố (cha)"), ("Amĭ", "Mẹ (má)"), ("Ba", "Mang"), ("Êkei", "Nam (người)"),
                              ("Dhŭng", "Nam (miền, hướng)"), ("Ală", "Mắt"), ("Mta", "Mắt")):
            e = LexicalEntry(canonical_form=form, normalized_form=search_key(form))
            db.add(e)
            db.flush()
            db.add(LexicalSense(entry_id=e.id, sense_number=1, definition_vi=meaning, definition_vi_key=search_key(meaning),
                                status="verified", verification_level="team_approved"))
        db.commit()
    term_index.invalidate()


@pytest.fixture
def machine(monkeypatch):
    """Máy dịch giả: dịch từng từ, và nhớ câu đã nhận."""
    seen = []

    def translate(lines, source, target):
        seen.extend(lines)
        table = {"bố": "ama", "ba": "tlâo", "tôi": "kâo", "đi": "nao"}
        return [" ".join(table.get(w, "") for w in senses.tokens(x)).strip() for x in lines]
    monkeypatch.setattr(mt, "available", lambda s, t: True)
    monkeypatch.setattr(mt, "translate", translate)
    monkeypatch.setattr(mt, "info", lambda d: type("I", (), {"model_version": "gia"})())
    return seen


@pytest.fixture
def fake_llm(monkeypatch):
    class Fake:
        replies: list = []
        calls: list = []
    fake = Fake()
    fake.calls = []

    def chat(system, messages, feature, as_json=False):
        fake.calls.append((feature, messages))
        reply = fake.replies.pop(0)
        return Reply(reply if isinstance(reply, str) else json.dumps(reply), "gia", 1, 1)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", chat)
    return fake


def ask(client, question, session=None, headers=None, status=200, **kw):
    r = client.post("/api/v1/assistant/ask", headers=headers or {}, json={"question": question, "session_id": session, **kw})
    assert r.status_code == status, r.text
    return r.json().get("data")


@pytest.mark.parametrize("text,want", [
    ("ba tôi đi làm rẫy", [1]), ("tôi có ba con bò", [0]), ("Ba mua ba con bò", [1, 0]), ("số ba", [0]), ("ba má tôi", [1]),
    ("ba", [None]), ("tôi thấy ba", [None]), ("con thương ba", [1]), ("nhà có ba người", [0])])
def test_context_decides_or_stays_silent(text, want):
    assert [senses.by_context(text, w, n) for w, n in senses.mentions(text) if w == "ba"] == want


def test_fixed_phrases_are_not_homographs():
    assert senses.mentions("người ta nuôi ba ba") == [] and senses.mentions("đàn ông") == []


def test_ambiguous_word_forces_a_choice_then_uses_it(client):
    d = ask(client, "ba tiếng Ê Đê là gì?")
    assert d["route"] == "clarify" and d["speak"] is None and d["entries"] == []
    assert [(o["meaning"], o["ede"]) for o in d["senses"][0]["options"]] == [("số 3", "Tlâo"), ("bố, cha", "Ama")]
    father = ask(client, "bố, cha", d["session_id"], choice={"trace_id": d["trace_id"], "at": 0, "index": 1})
    assert father["route"] == "lookup" and [e["ede"] for e in father["entries"]] == ["Ama"] and father["router"] == "choice"
    number = ask(client, "số 3", d["session_id"], choice={"trace_id": father["trace_id"], "at": 0, "index": 0})  # đổi ý
    assert [e["ede"] for e in number["entries"]] == ["Tlâo"]


@pytest.mark.parametrize("reply,ede", [("bố", "Ama"), ("ý mình là bố", "Ama"), ("2", "Ama"),
                                       ("nghĩa thứ nhất", "Tlâo"), ("số 3 nhé", "Tlâo")])
def test_choice_can_be_typed(client, reply, ede):
    d = ask(client, "ba tiếng Ê Đê là gì?")
    assert [e["ede"] for e in ask(client, reply, d["session_id"])["entries"]] == [ede]


def test_new_question_is_not_taken_as_the_choice(client):
    d = ask(client, "ba tiếng Ê Đê là gì?")
    assert ask(client, "mẹ tiếng Ê Đê là gì?", d["session_id"])["entries"][0]["ede"] == "Amĭ"


def test_sentence_is_rewritten_by_sense_before_machine_translation(client, machine):
    d = ask(client, "dịch: Ba tôi đi")
    assert machine == ["Bố tôi đi"] and d["route"] == "translate"
    assert d["translation"]["text"] == "ama kâo nao" and d["translation"]["source_text"] == "Ba tôi đi"
    assert d["translation"]["machine"]
    assert "bố, cha (Ama)" in d["answer"]


def test_unclear_sentence_waits_for_the_user(client, machine):
    d = ask(client, "dịch câu: tôi thấy ba")
    assert d["route"] == "clarify" and machine == []
    assert ask(client, "bố", d["session_id"])["translation"]["source_text"] == "tôi thấy ba" and machine == ["tôi thấy bố"]


def test_correction_after_the_answer(client, machine):
    d = ask(client, "dịch: ba tôi đi")
    fixed = ask(client, "không, ý mình là số 3", d["session_id"])
    assert machine[-1] == "ba tôi đi" and fixed["senses"][0]["pick"] == 0


def test_word_is_also_an_ede_word_when_the_direction_is_unknown(client):
    options = ask(client, "ba")["senses"][0]["options"]
    assert [o["ede"] for o in options] == ["Tlâo", "Ama", "Ba"]


def test_dictionary_notes_become_choices_but_synonyms_do_not(client):
    assert ask(client, "nam tiếng Ê Đê là gì")["route"] == "clarify"
    d = ask(client, "mắt tiếng Ê Đê là gì")
    assert d["route"] == "lookup" and len(d["entries"]) == 2


def test_follow_up_without_llm(client):
    d = ask(client, "bố tiếng Ê Đê là gì?")
    d = ask(client, "còn mẹ thì sao?", d["session_id"])
    assert d["entries"][0]["ede"] == "Amĭ"
    assert ask(client, "đọc từ đó", d["session_id"])["speak"] == "Amĭ"


def test_llm_reads_the_conversation_and_picks(client, fake_llm, machine):
    fake_llm.replies = [{"route": "general", "term": ""}, "Bạn kể về gia đình nhé."]
    d = ask(client, "mình đang viết về gia đình")
    fake_llm.replies = [{"route": "translate", "term": "tôi thấy ba", "source": "vi", "ambiguous": [
        {"word": "ba", "nth": 0, "pick": 1, "why": "Bạn đang viết về gia đình.",
         "options": [{"meaning": "con số", "synonym": "số 3"}, {"meaning": "cha", "synonym": "bố"}]}]}]
    d = ask(client, "dịch giúp: tôi thấy ba", d["session_id"])
    assert machine == ["tôi thấy bố"] and "Bạn đang viết về gia đình." in d["answer"]
    assert any("viết về gia đình" in m["content"] for m in fake_llm.calls[-1][1])


def test_reading_the_last_sentence_speaks_its_translation(client, machine):
    d = ask(client, "dịch: ba tôi đi")
    d = ask(client, "đọc câu đó", d["session_id"])
    assert d["route"] == "pronounce" and d["speak"] == d["translation"]["text"] == "ama kâo nao" and len(machine) == 1
    assert ask(client, "đọc lại câu đó", d["session_id"])["speak"] == "ama kâo nao"


def test_llm_finds_words_outside_the_table_but_ede_comes_from_the_dictionary(client, fake_llm):
    fake_llm.replies = [{"route": "lookup", "term": "nhà ta", "source": "vi", "ambiguous": [
        {"word": "ta", "nth": 0, "pick": None, "options": [
            {"meaning": "bố mình", "synonym": "bố"}, {"meaning": "mẹ mình", "synonym": "mẹ"}]}]}]
    d = ask(client, "nhà ta")
    assert d["route"] == "clarify" and [o["ede"] for o in d["senses"][0]["options"]] == ["Ama", "Amĭ"]


@pytest.mark.parametrize("junk", [
    [{"word": "ba", "nth": "x", "options": "y", "pick": 9}], [{"word": "ba", "nth": [1]}], ["ba"],
    [{"word": "đi", "nth": 0, "options": [1, 2], "pick": 0}], {"a": 1}])
def test_bad_llm_output_never_breaks_the_answer(client, fake_llm, junk):
    fake_llm.replies = [{"route": "lookup", "term": "ba", "source": "vi", "ambiguous": junk}]
    assert ask(client, "ba")["route"] == "clarify"


def test_bad_or_foreign_choice_is_refused(client):
    a, b = make_user(client, "lan"), make_user(client, "binh")
    d = ask(client, "ba tiếng Ê Đê là gì?", headers=a["headers"])
    good = {"trace_id": d["trace_id"], "at": 0, "index": 0}
    ask(client, "x", d["session_id"], b["headers"], 409, choice=good)
    for bad in ({"at": 5}, {"index": 9}, {"trace_id": "khong-co"}):
        ask(client, "x", d["session_id"], a["headers"], 409, choice={**good, **bad})


def test_conversations_can_be_reopened_only_by_their_owner(client):
    a, b = make_user(client, "lan"), make_user(client, "binh")
    d = ask(client, "ba tiếng Ê Đê là gì?", headers=a["headers"])
    ask(client, "bố", d["session_id"], a["headers"])
    listed = client.get("/api/v1/assistant/sessions", headers=a["headers"]).json()["data"]
    assert [(x["session_id"], x["title"]) for x in listed] == [(d["session_id"], "ba tiếng Ê Đê là gì?")]
    url = f"/api/v1/assistant/sessions/{d['session_id']}"
    turns = client.get(url, headers=a["headers"]).json()["data"]
    assert [t["route"] for t in turns] == ["clarify", "lookup"] and turns[0]["senses"][0]["options"][1]["ede"] == "Ama"
    assert client.get(url, headers=b["headers"]).json()["data"] == [] and client.get(url).json()["data"] == []
    assert client.get("/api/v1/assistant/sessions").status_code == 401
    assert client.get(f"/api/v1/assistant/sessions/{uuid.uuid4()}").json()["data"] == []
