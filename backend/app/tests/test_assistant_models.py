"""Chọn mô hình cho trợ lý: Gemini hoặc mô hình Hriăm chạy trong dự án. LLM và mạng luôn được giả lập."""
from __future__ import annotations

import json
from dataclasses import replace

import httpx
import pytest

from app.core.config import settings
from app.integrations import llm as llm_module
from app.integrations.llm import llm


class Answer:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


@pytest.fixture
def network(monkeypatch):
    """Ghi lại mọi địa chỉ được gọi; trả lời như một máy chủ LLM xếp câu chào vào loại trò chuyện."""
    seen: list[str] = []
    replies = iter([json.dumps({"route": "general", "term": ""}), "Chào bạn."] * 3)

    def post(url, json=None, headers=None, timeout=None):
        seen.append(url)
        return Answer({"choices": [{"message": {"content": next(replies)}}], "usage": {}})

    def get(url, timeout=None):
        seen.append(url)
        return Answer({})
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(llm, "_ping", (0.0, None))
    return seen


def configure(monkeypatch, gemini="", hriam=""):
    monkeypatch.setattr(llm_module, "settings", replace(settings, gemini_api_key=gemini, llm_api_key="", hriam_llm_url=hriam,
                                                        llm_fallback_model=""))


def ask(client, **body):
    r = client.post("/api/v1/assistant/ask", json={"question": "chào bạn", **body})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_models_say_why_a_model_cannot_be_used(client, monkeypatch, network):
    configure(monkeypatch, gemini="k")
    d = client.get("/api/v1/assistant/models").json()["data"]
    assert d["default"] == "gemini" and d["gemini"]["available"] and d["gemini"]["sends_data_externally"]
    assert not d["hriam"]["available"] and "HRIAM_LLM_URL" in d["hriam"]["reason"] and not d["hriam"]["sends_data_externally"]


def test_hriam_server_that_does_not_answer_is_greyed_out(client, monkeypatch, network):
    configure(monkeypatch, hriam="http://127.0.0.1:8081/v1")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("tắt")))
    d = client.get("/api/v1/assistant/models").json()["data"]
    assert d["default"] is None and "không phản hồi" in d["hriam"]["reason"] and "GEMINI_API_KEY" in d["gemini"]["reason"]


def test_each_answer_says_which_model_was_used(client, monkeypatch, network):
    configure(monkeypatch, gemini="k", hriam="http://127.0.0.1:8081/v1")
    d = ask(client, model="gemini")
    assert d["model"] == {"choice": "gemini", "used": settings.gemini_model, "failed": False}
    assert network and all(u.startswith(llm_module.GEMINI_OPENAI) for u in network)
    network.clear()
    d = ask(client, model="hriam", session_id=d["session_id"])
    assert d["model"]["used"] == "hriam" and network and all(u.startswith("http://127.0.0.1:8081/v1") for u in network)


def test_hriam_failing_falls_back_to_rules_not_to_google(client, monkeypatch, network):
    configure(monkeypatch, gemini="k", hriam="http://127.0.0.1:8081/v1")

    def down(url, **kw):
        network.append(url)
        raise httpx.ConnectError("tắt")
    monkeypatch.setattr(httpx, "post", down)
    d = ask(client, model="hriam")
    assert d["model"] == {"choice": "hriam", "used": None, "failed": True} and d["router"] == "rules-v2"
    assert not any("googleapis" in u for u in network)


def test_hriam_not_configured_answers_by_rules(client, monkeypatch, network):
    configure(monkeypatch, gemini="k")
    d = ask(client, model="hriam")
    assert d["router"] == "rules-v2" and d["model"]["used"] is None and network == []


def test_unknown_model_is_rejected(client):
    assert client.post("/api/v1/assistant/ask", json={"question": "chào", "model": "gpt"}).status_code == 422
