"""API đọc chữ Ê Đê. Test chạy với TTS_ENABLED=false (không tải mô hình): kiểm tra cách đọc và lỗi."""
from __future__ import annotations


def test_pronounce_returns_reading(client):
    r = client.get("/api/v1/speech/pronounce", params={"text": "Kbâo"})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["reading"] == "cơ-bâu"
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
    assert all(data[k]["sends_data_externally"] is False and "MMS" in data[k]["license"] for k in ("tts", "asr"))


def test_models_are_never_loaded_at_the_same_time(monkeypatch):
    """Nạp song song làm transformers hỏng trọng số (dịch báo 502 tới khi khởi động lại)."""
    import sys
    import threading
    import time
    from types import SimpleNamespace

    from app.integrations.asr import AsrAdapter, ede_ctc
    from app.integrations.mt import NllbAdapter
    from app.integrations.tts import TtsAdapter, ede_tts
    active, most = [], []

    def slow(*_):
        active.append(1)
        most.append(len(active))
        time.sleep(0.05)
        active.pop()
        return lambda lines: lines
    monkeypatch.setattr(ede_ctc, "Listener", slow)
    monkeypatch.setattr(ede_tts, "NativeSpeaker", slow)
    monkeypatch.setitem(sys.modules, "translate", SimpleNamespace(Translator=slow))
    mt = NllbAdapter()
    mt.paths = {"ede2vi": "x", "vi2ede": "y"}

    def speak():
        try:
            TtsAdapter().wav("a")
        except AttributeError:  # giọng giả không có say()
            pass
    jobs = [threading.Thread(target=f) for f in (AsrAdapter()._load, speak, lambda: mt.translate(["a"], "ede", "vi"))]
    [j.start() for j in jobs]
    [j.join() for j in jobs]
    assert most == [1, 1, 1]
