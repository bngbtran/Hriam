"""API đọc chữ Ê Đê. Test chạy với TTS_ENABLED=false (không tải mô hình): kiểm tra cách đọc và lỗi."""
from __future__ import annotations


def test_pronounce_returns_reading(client):
    r = client.get("/api/v1/speech/pronounce", params={"text": "Kbâo"})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["reading"] == "cơ-bâu"
    assert data["tts_text"] == "cơ bâu"
    assert data["audio_available"] is False


def test_pronounce_sentence_with_breve_and_apostrophe(client):
    data = client.get("/api/v1/speech/pronounce", params={"text": "Hơ'ĕč hmưi, Si anăn ih?"}).json()["data"]
    assert data["reading"] == "hơ-ech hơ-mưi, si a-năn i?"


def test_pronounce_validates_input(client):
    assert client.get("/api/v1/speech/pronounce", params={"text": "  "}).json()["error"]["code"] == "EMPTY_TEXT"
    r = client.get("/api/v1/speech/pronounce", params={"text": "a" * 301})
    assert r.status_code == 413


def test_audio_disabled_returns_503(client):
    r = client.get("/api/v1/speech/pronounce.wav", params={"text": "Kbâo"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "TTS_DISABLED"


def test_capabilities(client):
    data = client.get("/api/v1/speech/capabilities").json()["data"]
    assert data["sends_data_externally"] is False and "MMS" in data["license"]
