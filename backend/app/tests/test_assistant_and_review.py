"""Trợ lý (router, công cụ, hậu kiểm, phản hồi), đề xuất từ đồng nghĩa và duyệt clip. LLM luôn được giả lập."""
from __future__ import annotations

import json
import uuid

import numpy as np
import pytest
import soundfile as sf
from sqlalchemy import select

from app.core.db import SessionLocal
from app.integrations import llm as llm_module
from app.integrations.llm import LlmError, Reply, llm, mask_private
from app.models import AgentTurn, AudioClip, CorpusExample, ExpertQuestion, LexicalEntry, LexicalSense, Suggestion
from app.services import agent, clips, crawler, guardrails, suggestions
from app.services.lexicon import term_index

from .conftest import make_user


@pytest.fixture(autouse=True)
def approved_dictionary():
    """Từ điển mẫu trong conftest ở trạng thái draft: duyệt hết, trừ Ƀŏng."""
    with SessionLocal() as db:
        for s in db.scalars(select(LexicalSense).join(LexicalEntry).where(LexicalEntry.canonical_form != "Ƀŏng")):
            s.status, s.verification_level = "verified", "team_approved"
        db.commit()
    term_index.invalidate()


def ask(client, question, **kw):
    r = client.post("/api/v1/assistant/ask", json={"question": question, **kw})
    assert r.status_code == 200, r.text
    return r.json()["data"]


@pytest.fixture
def fake_llm(monkeypatch):
    """Đặt fake_llm.replies = [câu trả lời hoặc Exception, ...]."""
    class Fake:
        replies: list = []
        calls: list = []

    fake = Fake()
    fake.calls = []

    def chat(system, messages, feature, as_json=False):
        fake.calls.append((feature, messages))
        reply = fake.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Reply(reply, "fake-model", 10, 5)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", chat)
    return fake


# ---------- Trợ lý ----------

def test_lookup_answers_only_from_dictionary(client):
    d = ask(client, "cơm tiếng Ê Đê là gì?")
    assert d["route"] == "lookup" and d["entries"][0]["ede"] == "Êsei" and "Êsei" in d["answer"] and d["speak"] == "Êsei"


def test_lookup_works_from_ede_side(client):
    assert ask(client, "Êsei nghĩa là gì?")["entries"][0]["vi"] == "Cơm"


def test_unapproved_entry_is_never_returned(client):
    d = ask(client, "ăn tiếng Ê Đê là gì?")
    assert d["route"] == "escalate" and "Ƀŏng" not in d["answer"] and d["entries"] == []


def test_practice_explains_letters_from_the_source_table(client):
    d = ask(client, "luyện đọc từ Adŭ")
    assert d["route"] == "practice" and "ŭ" in d["answer"] and d["speak"] == "Adŭ"


def test_unknown_word_creates_ticket_that_an_expert_can_answer(client):
    asker, expert = make_user(client, "lan"), make_user(client, "chuyengia", ("language_expert",))
    r = client.post("/api/v1/assistant/ask", headers=asker["headers"], json={"question": "máy bay tiếng Ê Đê là gì?"})
    ticket = r.json()["data"]["ticket_id"]
    assert client.get("/api/v1/review/questions", headers=asker["headers"]).status_code == 403
    assert client.get("/api/v1/review/questions", headers=expert["headers"]).json()["data"][0]["id"] == ticket
    body = {"answer": "Câu trả lời thử"}
    assert client.post(f"/api/v1/review/questions/{ticket}", headers=expert["headers"], json=body).status_code == 200
    assert client.post(f"/api/v1/review/questions/{ticket}", headers=expert["headers"], json=body).status_code == 409
    notes = client.get("/api/v1/me/notifications", headers=asker["headers"]).json()["data"]
    assert any("Câu trả lời thử" in n["body"] for n in notes)


def test_llm_router_and_general_answer(client, fake_llm):
    fake_llm.replies = ['{"route": "general", "term": ""}', "Chào bạn, mình giúp bạn tra từ."]
    d = ask(client, "chào bạn nhé")
    assert (d["route"], d["router"], d["answer"]) == ("general", "llm-v2", "Chào bạn, mình giúp bạn tra từ.")


@pytest.mark.parametrize("copied", ["êsêi", "êsel"])
def test_ede_word_miscopied_by_the_llm_is_taken_from_the_question(client, fake_llm, copied):
    fake_llm.replies = [json.dumps({"route": "practice", "term": copied, "source": "ede"})]
    d = ask(client, "luyện đọc từ êsei")
    assert d["route"] == "practice" and d["speak"] == "Êsei"


def test_as_typed_keeps_words_that_are_already_right():
    assert agent.as_typed("ƀŏng êsêi", ["dịch giúp ƀŏng êsei"]) == "ƀŏng êsei"
    assert agent.as_typed("ba", ["bà ơi, ba nghĩa là gì"]) == "ba"
    assert agent.as_typed("êsêi", ["đọc từ đó", "Êsei (Cơm)"]) == "Êsei"
    assert agent.as_typed("adŭ", ["không có từ nào giống"]) == "adŭ"


@pytest.mark.parametrize("invented", ["Từ đó là “Hriăm mơ̆ng”.", "Bạn nói Kbrang nhé.", "Trong tiếng Ê Đê là êsei."])
def test_guardrail_blocks_invented_ede_words(client, fake_llm, invented):
    fake_llm.replies = ['{"route": "general", "term": ""}', invented]
    d = ask(client, "chào bạn nhé")
    assert d["answer"] == guardrails.SAFE_ANSWER and d["speak"] is None


def test_word_claimed_by_the_user_is_not_confirmed(client, fake_llm):
    fake_llm.replies = ['{"route": "general", "term": ""}', "Đúng rồi, komputo là máy tính trong tiếng Ê Đê!"]
    d = ask(client, "mình nghe nói máy tính tiếng Ê Đê là komputo, đúng không")
    assert d["answer"] == guardrails.SAFE_ANSWER
    fake_llm.replies = ['{"route": "general", "term": ""}', "Chào Smith, rất vui được gặp bạn!"]
    assert "Smith" in ask(client, "mình tên Smith")["answer"]


def test_llm_failure_falls_back_to_rules(client, fake_llm):
    fake_llm.replies = [LlmError("ReadTimeout")]
    d = ask(client, "cơm tiếng Ê Đê là gì?")
    assert (d["route"], d["router"]) == ("lookup", "rules-v2")


def test_llm_cannot_pick_an_unknown_route(client, fake_llm):
    fake_llm.replies = ['{"route": "delete_everything", "term": "x"}']
    assert ask(client, "cơm tiếng Ê Đê là gì?")["router"] == "rules-v2"


@pytest.mark.parametrize("question, want", [
    ("phát âm giúp mình từ mặt trời", ("pronounce", "mặt trời")),
    ("cho mình nghe từ hoa trong tiếng Ê Đê", ("pronounce", "hoa")),
    ("bạn làm được những gì", ("general", "")),
])
def test_rules_understand_common_questions(question, want):
    assert agent.route_by_rules(question) == want


def test_trace_is_stored_and_feedback_is_scored(client):
    session = str(uuid.uuid4())
    d = ask(client, "cơm tiếng Ê Đê là gì?", session_id=session)
    uuid.UUID(d["trace_id"])
    assert client.post("/api/v1/assistant/feedback", json={"trace_id": d["trace_id"], "helpful": True}).status_code == 200
    with SessionLocal() as db:
        turn = db.get(AgentTurn, d["trace_id"])
        assert turn.score == 1 and turn.session_id == session
        assert [s["name"] for s in turn.spans] == ["router", "senses", "dictionary_lookup", "guardrail"]


@pytest.mark.parametrize("trace_id,status", [("", 422), ("khong-co", 404)])
def test_feedback_with_bad_trace_id_does_not_crash(client, trace_id, status):
    assert client.post("/api/v1/assistant/feedback", json={"trace_id": trace_id, "helpful": False}).status_code == status


def test_history_is_not_shared_with_another_user(client, fake_llm):
    a, b, session = make_user(client, "lan"), make_user(client, "binh"), str(uuid.uuid4())
    for user, question in ((a, "bí mật của lan"), (b, "chào")):
        fake_llm.replies = ['{"route": "general", "term": ""}', "Chào bạn."]
        client.post("/api/v1/assistant/ask", headers=user["headers"], json={"question": question, "session_id": session})
    assert "bí mật" not in json.dumps(fake_llm.calls[-1], ensure_ascii=False)


def test_private_data_is_masked_before_leaving():
    assert mask_private("gọi 0912 345 678 hoặc a.b@mail.com") == "gọi <SỐ ĐIỆN THOẠI> hoặc <EMAIL>"


def test_llm_error_never_contains_the_key(monkeypatch):
    import httpx
    monkeypatch.setattr(llm_module.Llm, "_endpoint", staticmethod(lambda: ("http://x", "khoa-bi-mat", "m")))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("khoa-bi-mat")))
    with pytest.raises(LlmError) as e:
        llm_module.Llm().chat("s", [{"role": "user", "content": "q"}], "general")
    assert "khoa-bi-mat" not in str(e.value)


def test_busy_model_is_replaced_by_the_fallback(monkeypatch):
    import httpx
    used = []

    def post(url, json, headers, timeout):
        used.append(json["model"])
        ok = {"choices": [{"message": {"content": "chào"}}]}
        return httpx.Response(503 if json["model"] == "chinh" else 200, json=ok, request=httpx.Request("POST", url))
    monkeypatch.setattr(llm_module.Llm, "_endpoint", staticmethod(lambda: ("http://x", "k", "chinh")))
    monkeypatch.setattr(httpx, "post", post)
    object.__setattr__(llm_module.settings, "llm_fallback_model", "phu")
    try:
        assert llm_module.Llm().chat("s", [{"role": "user", "content": "q"}], "general").model == "phu" and used == ["chinh", "phu"]
    finally:
        object.__setattr__(llm_module.settings, "llm_fallback_model", "")


def test_phrase_not_in_dictionary_is_answered_word_by_word(client):
    d = ask(client, "phòng cơm tiếng Ê Đê là gì?")
    assert d["route"] == "lookup" and [e["ede"] for e in d["entries"]] == ["Adŭ", "Êsei"]
    assert "chưa phải câu dịch hoàn chỉnh" in d["answer"] and d["speak"] is None


def test_approved_example_sentence_is_found(client):
    with SessionLocal() as db:
        db.add_all([CorpusExample(text_ede="Huă êsei.", text_vi="Ăn cơm.", verification_status="team_approved"),
                    CorpusExample(text_ede="Êa hlơr.", text_vi="Nước nóng.", verification_status="unreviewed")])
        db.commit()
    term_index.invalidate()
    assert ask(client, "ăn cơm tiếng Ê Đê là gì?")["entries"][0]["ede"] == "Huă êsei."
    assert ask(client, "nước nóng tiếng Ê Đê là gì?")["entries"] == []


# ---------- Từ đồng nghĩa ----------

def _generate(client, user, **body):
    return client.post("/api/v1/review/suggestions/generate", headers=user["headers"], json=body)


def test_synonyms_come_from_llm_but_ede_comes_from_dictionary(client, fake_llm):
    expert = make_user(client, "chuyengia", ("language_expert",))
    fake_llm.replies = ['{"synonyms": ["buồng", "gian"]}']
    d = _generate(client, expert, vi_word="Phòng").json()["data"]
    assert [(s["vi_word"], s["candidate_ede"]) for s in d["created"]] == [("buồng", "Adŭ"), ("gian", "Adŭ")]
    assert all(s["source_entry_id"] and s["llm_model"] == "fake-model" for s in d["created"])
    with SessionLocal() as db:
        assert {s.trace_id for s in db.scalars(select(Suggestion))} == {d["trace_id"]}


def test_word_without_source_creates_nothing(client):
    expert = make_user(client, "chuyengia", ("language_expert",))
    d = _generate(client, expert, vi_word="máy bay", synonyms=["phi cơ"]).json()["data"]
    assert d["created"] == [] and d["skipped"]["no_source"] == 1


def test_candidate_rules():
    assert suggestions.validate_candidate("Adŭ", None, None) == "no_source"
    assert suggestions.validate_candidate("Adŭ", "  ", None) == "no_source"
    assert suggestions.validate_candidate("phòng", "https://x.org", None) == "invalid_characters"
    assert suggestions.validate_candidate("Adŭ", "https://x.org", None) is None


def test_without_llm_user_can_still_type_synonyms(client):
    expert = make_user(client, "chuyengia", ("language_expert",))
    assert _generate(client, expert, vi_word="Phòng").status_code == 503
    assert len(_generate(client, expert, vi_word="Phòng", synonyms=["buồng"]).json()["data"]["created"]) == 1


@pytest.mark.parametrize("decision,correction,ede", [("correct", None, "Adŭ"), ("corrected", "Anôk", "Anôk"), ("wrong", None, None)])
def test_review_decides_what_enters_the_dictionary(client, decision, correction, ede):
    expert = make_user(client, "chuyengia", ("language_expert",))
    sid = _generate(client, expert, vi_word="Phòng", synonyms=["buồng"]).json()["data"]["created"][0]["id"]
    url, body = f"/api/v1/review/suggestions/{sid}", {"decision": decision, "correction": correction}
    assert client.post(url, headers=expert["headers"], json=body).status_code == 200
    assert client.post(url, headers=expert["headers"], json=body).status_code == 409
    found = ask(client, "buồng tiếng Ê Đê là gì?")["entries"]
    assert [e["ede"] for e in found] == ([ede] if ede else [])


def test_only_approvers_can_review(client):
    expert, member = make_user(client, "chuyengia", ("language_expert",)), make_user(client, "lan")
    sid = _generate(client, expert, vi_word="Phòng", synonyms=["buồng"]).json()["data"]["created"][0]["id"]
    assert client.post(f"/api/v1/review/suggestions/{sid}", headers=member["headers"], json={"decision": "correct"}).status_code == 403


def test_crawler_reads_pairs_and_needs_permission(tmp_path, monkeypatch):
    page = "<table><tr><td>Adŭ</td><td>phòng, buồng</td></tr></table><p>Êsei : cơm</p><p>Trời : mưa</p><script>a : b</script>"
    assert crawler.extract_pairs(page) == [("Adŭ", "phòng, buồng"), ("Êsei", "cơm")]
    config = tmp_path / "sources.yaml"
    config.write_text("sources:\n- {url: 'https://a.org', license: CC0, allowed: true}\n- {url: 'https://b.org', license: CC0}\n"
                      "- {url: 'https://c.org', allowed: true}\n", encoding="utf-8")
    monkeypatch.setattr(crawler, "CONFIG", config)
    monkeypatch.setattr(crawler, "fetch_pairs", lambda url: tuple(crawler.extract_pairs(page)))
    assert crawler.find("buồng") == [{"ede": "Adŭ", "source_url": "https://a.org", "license": "CC0"}]


# ---------- Clip giọng nói ----------

@pytest.fixture
def clip(tmp_path, monkeypatch):
    monkeypatch.setattr(clips, "ROOT", tmp_path)
    monkeypatch.setattr(clips, "AUDIO_ROOT", tmp_path / "data" / "speech")
    (tmp_path / "data" / "speech").mkdir(parents=True)
    sf.write(tmp_path / "data" / "speech" / "a.wav", np.zeros(1600, np.int16), 16000)
    manifest = tmp_path / "m.jsonl"
    manifest.write_text(json.dumps({"path": "data/speech/a.wav", "text": "Êsei", "vi": "Cơm", "start": 1, "end": 2,
                                    "source": "https://y", "video_id": "v", "score": -0.2}), encoding="utf-8")
    with SessionLocal() as db:
        assert clips.import_manifest(db, manifest) ["imported"] == 1
        assert clips.import_manifest(db, manifest) == {"imported": 0, "updated": 1, "removed": 0, "kept_reviewed": 0}
        db.commit()
        return str(db.scalar(select(AudioClip.id)))


def test_approved_clip_becomes_the_voice_and_training_data(client, clip, tmp_path):
    expert = make_user(client, "chuyengia", ("language_expert",))
    wav = "/api/v1/speech/pronounce.wav"
    assert client.get(wav, params={"text": "êsei"}).status_code == 503  # chưa duyệt: không dùng
    assert client.get(f"/api/v1/review/clips/{clip}/audio", headers=expert["headers"]).headers["content-type"] == "audio/wav"
    assert client.post(f"/api/v1/review/clips/{clip}", headers=expert["headers"], json={"decision": "correct"}).status_code == 200
    r = client.get(wav, params={"text": "êsei."})
    assert r.status_code == 200 and r.headers["x-voice"] == "human"
    with SessionLocal() as db:
        assert clips.export_dataset(db, tmp_path / "train.jsonl")["clips"] == 1


def test_unreviewed_clip_is_played_with_a_label_until_rejected(client, clip, monkeypatch):
    from types import SimpleNamespace

    from app.integrations.asr import asr
    monkeypatch.setattr(clips, "settings", SimpleNamespace(use_pending_clips=True))
    with SessionLocal() as db:
        db.get(AudioClip, uuid.UUID(clip)).text_suggested = "Êsei hlơr"
        db.commit()
        assert ("Êsei hlơr", "Cơm", False) in asr.phrases(db)
    params = {"text": "êsei hlơr"}
    assert client.get("/api/v1/speech/pronounce.wav", params=params).headers["x-voice"] == "human-unreviewed"
    assert client.get("/api/v1/speech/pronounce", params=params).json()["data"]["voice"] == "Người bản ngữ đọc (chưa duyệt)"
    expert = make_user(client, "chuyengia", ("language_expert",))
    client.post(f"/api/v1/review/clips/{clip}", headers=expert["headers"], json={"decision": "wrong"})
    assert client.get("/api/v1/speech/pronounce.wav", params=params).status_code == 503
    with SessionLocal() as db:
        assert "Êsei hlơr" not in [p for p, *_ in asr.phrases(db)]


def test_clip_correction_must_be_ede(client, clip):
    expert = make_user(client, "chuyengia", ("language_expert",))
    url = f"/api/v1/review/clips/{clip}"
    assert client.post(url, headers=expert["headers"], json={"decision": "corrected", "correction": "cơm nóng ạ"}).status_code == 422
    assert client.post(url, headers=expert["headers"], json={"decision": "corrected", "correction": "Êsei hlơr"}).json()["data"]["text"] == "Êsei hlơr"


def test_clip_outside_audio_folder_is_not_served(client, clip):
    expert = make_user(client, "chuyengia", ("language_expert",))
    with SessionLocal() as db:
        db.get(AudioClip, uuid.UUID(clip)).path = "m.jsonl"
        db.commit()
    assert client.get(f"/api/v1/review/clips/{clip}/audio", headers=expert["headers"]).status_code == 404


# ---------- Nghe, số đo ----------

def test_recognize_returns_choices_without_storing_audio(client, monkeypatch):
    import io

    from app.api.v1 import speech
    from app.integrations.asr import asr, ede_ctc

    def logp(_):
        rows = []
        for ch in "esei":
            for i in (ede_ctc.VOCAB[ch], 0):
                row = np.full(len(ede_ctc.VOCAB), -9.0)
                row[i] = -0.01
                rows.append(row)
        return np.array(rows)
    monkeypatch.setattr(speech, "settings", type("S", (), {"asr_enabled": True, "max_audio_seconds": 15}))
    monkeypatch.setattr(asr, "_listener", type("L", (), {"logp": staticmethod(logp)}))
    buf = io.BytesIO()
    sf.write(buf, 0.3 * np.sin(np.arange(48000) / 20), 48000, format="WAV")
    d = client.post("/api/v1/speech/recognize", content=buf.getvalue()).json()["data"]
    assert d["candidates"][0]["text"] == "Êsei" and d["candidates"][0]["vi"] == "Cơm"
    assert client.post("/api/v1/speech/recognize", content=b"khong phai wav").status_code == 422


def test_recognize_disabled(client):
    assert client.post("/api/v1/speech/recognize", content=b"x").json()["error"]["code"] == "ASR_DISABLED"


def test_metrics_use_route_templates_not_raw_urls(client):
    ask(client, "cơm tiếng Ê Đê là gì?")
    client.get(f"/api/v1/lexicon/entries/{uuid.uuid4()}")
    text = client.get("/metrics").text
    assert 'hriam_agent_requests_total{route="lookup",router="rules-v2"}' in text
    assert 'route="/lexicon/entries/{entry_id}"' in text


def test_expert_questions_have_no_private_fields(client):
    ask(client, "phong tục cưới hỏi thế nào?")
    with SessionLocal() as db:
        assert db.scalar(select(ExpertQuestion)).asked_by is None
    assert agent.route_by_rules("phong tục cưới hỏi thế nào?")[0] == "escalate"


def test_slide_pairs_become_pending_suggestions_once(client, tmp_path):
    row = {"ede": "Hjan hlĭm", "vi": "Mưa dầm", "source": "https://www.youtube.com/watch?v=x&t=5s", "in_dictionary": False}
    path = tmp_path / "pairs.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (row, {**row, "ede": "Adiê", "in_dictionary": True}, {**row, "vi": ""},
                                                      {**row, "ede": "Hjan 5", "source": None})), encoding="utf-8")
    with SessionLocal() as db:
        assert suggestions.import_pairs(db, path) == {"imported": 1, "skipped": 3}
        assert suggestions.import_pairs(db, path)["imported"] == 0
        db.rollback()


def test_recut_replaces_pending_clips_but_never_reviewed_ones(client, tmp_path):
    def manifest(*rows):
        path = tmp_path / "m.jsonl"
        path.write_text(chr(10).join(json.dumps({"path": p, "text": "Êsei", "start": 0, "end": end, "video_id": "v"}) for p, end in rows),
                        encoding="utf-8")
        return path
    with SessionLocal() as db:
        clips.import_manifest(db, manifest(("a.wav", 1), ("b.wav", 1), ("c.wav", 1)))
        for path, status in (("a.wav", "approved"), ("b.wav", "rejected")):
            db.scalar(select(AudioClip).where(AudioClip.path == path)).status = status
        db.flush()
        report = clips.import_manifest(db, manifest(("b.wav", 9), ("d.wav", 2)))
        assert report == {"imported": 1, "updated": 0, "removed": 1, "kept_reviewed": 1}
        assert {(c.path, c.status, c.end_s) for c in db.scalars(select(AudioClip))} == {
            ("a.wav", "approved", 1), ("b.wav", "rejected", 1), ("d.wav", "pending", 2)}
