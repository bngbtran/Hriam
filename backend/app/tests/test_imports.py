"""Trích dữ liệu từ file tải lên: hàng chờ, duyệt, xuất. Phần OCR và dò giọng được thay bằng script giả."""
from __future__ import annotations

import csv
import io
import json
import time
import uuid
import zipfile

import numpy as np
import pytest
import soundfile as sf
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import AudioClip, LexicalEntry, MediaImport, MediaItem
from app.services import clips, imports

from .conftest import make_user

URL = "/api/v1/admin/imports"
ITEM = {"slide": 0, "raw": "Adiê hjan: Tri mưa", "ede": "Adiê hjan", "vi": "Trời mưa", "conf": 0.98, "pairing": "inline",
        "hits": [{"start": 1.0, "end": 2.0, "score": -0.2}, {"start": 3.0, "end": 4.0, "score": -0.9}]}
RESULT = {"duration": 6.0, "has_video": True, "has_audio": True, "speech": [[1.0, 2.0]], "versions": {"pipeline": "fake"},
          "slides": [{"start": 0.0, "end": 6.0, "image": "0.jpg", "lines": ["Adiê hjan: Tri mưa"]}],
          "items": [ITEM, {**ITEM, "raw": "Hjan", "ede": "Hjan", "vi": "", "pairing": "none", "hits": []}]}
WORKER = """
import json, sys, time
from pathlib import Path
folder = Path(sys.argv[1])
print("tiếng ồn của thư viện")
source = next(folder.glob("source.*")).read_bytes()
if source == b"hong":
    print("@@" + json.dumps({"error": "File hỏng."})); sys.exit(2)
print("@@" + json.dumps({"step": "ocr", "done": 1, "total": 2}), flush=True)
if source == b"lau":
    time.sleep(60)
(folder / "result.json").write_text(json.dumps(json.loads(RESULT_JSON)), encoding="utf-8")
"""


@pytest.fixture(autouse=True)
def fake_worker(tmp_path, monkeypatch):
    script = tmp_path / "worker.py"
    script.write_text(f"RESULT_JSON = {json.dumps(json.dumps(RESULT))}\n{WORKER}", encoding="utf-8")
    monkeypatch.setattr(imports, "SCRIPT", script)
    monkeypatch.setattr(imports, "available", lambda: True)
    monkeypatch.setattr(clips, "ROOT", tmp_path)
    monkeypatch.setattr(clips, "AUDIO_ROOT", tmp_path / "data" / "speech")
    yield
    while imports.runner._queue.unfinished_tasks:  # xong hẳn rồi mới sang test sau, vì test sau dựng lại cơ sở dữ liệu
        imports.runner._kill()
        time.sleep(0.05)


@pytest.fixture
def expert(client):
    return make_user(client, "chuyengia", ("language_expert",))["headers"]


def wait(client, headers, import_id, *until):
    for _ in range(200):
        row = client.get(f"{URL}/{import_id}", headers=headers).json()["data"]
        if row["status"] in until and (row["status"] != "running" or row["step"]):
            return row
        time.sleep(0.05)
    raise AssertionError(row)


def upload(client, headers, data=b"video", name="bai 1.mp4", **query):
    return client.post(URL, params={"filename": name, **query}, content=data, headers=headers)


@pytest.fixture
def ready(client, expert):
    """File đã xử lý xong, kèm âm thanh gốc 6 giây, hai kênh 44,1 kHz."""
    row = wait(client, expert, upload(client, expert, source="Bài giảng mưa", consent=True).json()["data"]["id"], "ready")
    where = imports.folder(uuid.UUID(row["id"]))
    tone = 0.3 * np.sin(np.arange(6 * 44100) * 2 * np.pi * 220 / 44100)
    sf.write(where / "master.wav", np.stack([tone, tone], axis=1), 44100, subtype="PCM_16")
    np.save(where / "peaks.npy", np.arange(300, dtype=np.uint16).astype(np.uint8))
    return row


# ---------- Tải lên và xử lý ----------

def test_upload_is_processed_in_the_background(client, ready):
    assert [i["ede"] for i in ready["items"]] == ["Adiê hjan", "Hjan"]
    first, second = ready["items"]
    assert (first["start_s"], first["end_s"], len(first["hits"])) == (1.0, 2.0, 2)
    assert second["start_s"] is None and second["status"] == "pending"
    assert ready["filename"] == "bai 1.mp4" and ready["source"] == "Bài giảng mưa"


def test_same_file_is_not_processed_twice(client, expert, ready):
    again = upload(client, expert, name="ten khac.mp4")
    assert again.status_code == 200 and again.json()["data"]["duplicate"] and again.json()["data"]["id"] == ready["id"]
    assert len(list((imports.settings.storage_dir / "imports").glob(f"{ready['id']}*"))) == 1


def test_bad_uploads_leave_nothing_behind(client, expert, monkeypatch):
    where = imports.settings.storage_dir / "imports"
    before = set(where.glob("*")) if where.exists() else set()
    assert upload(client, expert, name="virus.exe").status_code == 415
    assert upload(client, expert, data=b"").status_code == 422
    monkeypatch.setattr(imports, "settings", type("S", (), {"max_import_mb": 0, "storage_dir": imports.settings.storage_dir}))
    assert upload(client, expert).status_code == 413
    assert (set(where.glob("*")) if where.exists() else set()) == before


def test_file_name_cannot_escape_the_folder(client, expert):
    row = upload(client, expert, name="../../app/main.mp4").json()["data"]
    assert row["filename"] == "main.mp4"
    assert (imports.folder(uuid.UUID(row["id"])) / "source.mp4").is_file()


def test_failed_file_shows_why_and_can_be_retried(client, expert):
    row = wait(client, expert, upload(client, expert, data=b"hong").json()["data"]["id"], "failed")
    assert row["error"] == "File hỏng."
    (imports.folder(uuid.UUID(row["id"])) / "source.mp4").write_bytes(b"tot")
    assert client.post(f"{URL}/{row['id']}/retry", headers=expert).status_code == 200
    assert wait(client, expert, row["id"], "ready")["error"] is None


def test_cancel_and_delete_stop_the_worker(client, expert):
    row = wait(client, expert, upload(client, expert, data=b"lau").json()["data"]["id"], "running")
    assert (row["step"], row["progress"]) == ("ocr", 0.5)
    assert client.post(f"{URL}/{row['id']}/cancel", headers=expert).json()["data"]["status"] == "cancelled"
    assert client.post(f"{URL}/{row['id']}/retry", headers=expert).status_code == 200
    wait(client, expert, row["id"], "running")
    assert client.delete(f"{URL}/{row['id']}", headers=expert).status_code == 200
    assert client.get(f"{URL}/{row['id']}", headers=expert).status_code == 404
    for _ in range(60):
        if not imports.folder(uuid.UUID(row["id"])).exists():
            break
        time.sleep(0.05)
    assert not imports.folder(uuid.UUID(row["id"])).exists()


def test_unfinished_files_resume_after_a_restart(client, expert, monkeypatch):
    monkeypatch.setattr(imports.runner, "submit", lambda _: None)
    row = upload(client, expert).json()["data"]
    with SessionLocal() as db:
        db.get(MediaImport, uuid.UUID(row["id"])).status = "running"
        db.commit()
    monkeypatch.undo()
    script = imports.folder(uuid.UUID(row["id"])) / "w.py"
    script.write_text(f"RESULT_JSON = {json.dumps(json.dumps(RESULT))}\n{WORKER}", encoding="utf-8")
    monkeypatch.setattr(imports, "SCRIPT", script)
    monkeypatch.setattr(imports, "available", lambda: True)
    imports.runner.resume()
    wait(client, expert, row["id"], "ready")


def test_permissions(client, ready):
    member = make_user(client, "thanhvien")["headers"]
    reader = make_user(client, "nguoixem", ("trusted_contributor",))["headers"]
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers=member).status_code == 403
    assert client.get(f"{URL}/{ready['id']}", headers=reader).status_code == 200
    assert upload(client, reader, data=b"x").status_code == 403
    item = f"{URL}/{ready['id']}/items/{ready['items'][0]['id']}"
    assert client.post(item, headers=reader, json={"action": "approve"}).status_code == 403
    assert client.delete(f"{URL}/{ready['id']}", headers=reader).status_code == 403


# ---------- Nghe và duyệt ----------

def test_listen_to_a_span(client, expert, ready):
    url = f"{URL}/{ready['id']}/audio"
    for cleaned in (False, True):
        r = client.get(url, params={"start": 1, "end": 2.5, "cleaned": cleaned}, headers=expert)
        info = sf.info(io.BytesIO(r.content))
        assert (info.samplerate, info.channels, round(info.duration, 2)) == (44100, 2, 1.5)
    for start, end in ((2, 1), (0, 600), (-1, 1), (1, 1.01)):
        assert client.get(url, params={"start": start, "end": end}, headers=expert).status_code == 422
    peaks = client.get(f"{URL}/{ready['id']}/peaks", params={"start": 1, "end": 2}, headers=expert).json()["data"]
    assert peaks == list(range(50, 100))


def test_approved_item_reaches_the_dictionary_and_the_voice(client, expert, ready):
    url = f"{URL}/{ready['id']}/items/{ready['items'][0]['id']}"
    edit = {"ede": "Adiê hjan", "vi": "Trời mưa", "start_s": 1.1, "end_s": 2.1}
    r = client.post(url, headers=expert, json={"action": "approve", "edit": edit})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["in_voice"] and r.json()["data"]["in_dictionary"]
    with SessionLocal() as db:
        clip = db.scalar(select(AudioClip))
        assert (clip.status, clip.text, clip.start_s, clip.consent, clip.source_video) == ("approved", "Adiê hjan", 1.1, True,
                                                                                           "Bài giảng mưa")
        info = sf.info(clips.audio_file(clip))
        assert (info.samplerate, info.channels, round(info.duration, 2)) == (16000, 1, 1.0)
        entry = db.scalar(select(LexicalEntry).where(LexicalEntry.canonical_form == "Adiê hjan"))
        assert entry.senses[0].definition_vi == "Trời mưa" and entry.senses[0].status == "verified"
        assert entry.notes == "Bài giảng mưa (0:00)"
    assert client.post(url, headers=expert, json={"action": "approve"}).status_code == 409
    # xoá file không làm mất thứ đã duyệt
    assert client.delete(f"{URL}/{ready['id']}", headers=expert).status_code == 200
    with SessionLocal() as db:
        assert clips.audio_file(db.scalar(select(AudioClip))).is_file() and not db.scalar(select(MediaItem))


def test_machine_text_is_kept_next_to_the_correction(client, expert, ready):
    url = f"{URL}/{ready['id']}/items/{ready['items'][0]['id']}"
    edit = {"ede": "Adiê dôk hjan", "vi": "Trời đang mưa", "start_s": 1, "end_s": 2}
    assert client.put(url, headers=expert, json=edit).json()["data"]["status"] == "pending"
    with SessionLocal() as db:
        item = db.get(MediaItem, uuid.UUID(ready["items"][0]["id"]))
        assert (item.ocr_text, item.ede_suggested, item.ede) == ("Adiê hjan: Tri mưa", "Adiê hjan", "Adiê dôk hjan")
    client.post(url, headers=expert, json={"action": "approve", "save_text": False})
    with SessionLocal() as db:
        clip = db.scalar(select(AudioClip))
        assert (clip.text, clip.text_suggested) == ("Adiê dôk hjan", "Adiê hjan")
        assert not db.scalar(select(LexicalEntry).where(LexicalEntry.canonical_form == "Adiê dôk hjan"))


def test_nothing_incomplete_is_approved(client, expert, ready):
    url = f"{URL}/{ready['id']}/items/{ready['items'][1]['id']}"
    codes = [client.post(url, headers=expert, json=body).json()["error"]["code"] for body in (
        {"action": "approve", "save_voice": False}, {"action": "approve", "save_text": False},
        {"action": "approve", "save_text": False, "save_voice": False},
        {"action": "approve", "edit": {"ede": "con 5 zebra", "vi": "x"}}, {"action": "approve", "edit": {"ede": "Hjan",
                                                                                                         "start_s": 1}},
        {"action": "approve", "edit": {"ede": "Hjan", "start_s": 5, "end_s": 90}}, {"action": "reopen"})]
    assert codes == ["MISSING_MEANING", "MISSING_SPAN", "NOTHING_TO_SAVE", "INVALID_EDE", "BAD_SPAN", "BAD_SPAN", "NOT_REJECTED"]
    with SessionLocal() as db:
        assert not db.scalar(select(AudioClip)) and db.get(MediaItem, uuid.UUID(ready["items"][1]["id"])).status == "pending"


def test_reject_reopen_and_add_by_hand(client, expert, ready):
    url = f"{URL}/{ready['id']}/items"
    item = f"{url}/{ready['items'][0]['id']}"
    assert client.post(item, headers=expert, json={"action": "reject"}).json()["data"]["status"] == "rejected"
    assert client.put(item, headers=expert, json={"ede": "x"}).status_code == 409
    assert client.post(item, headers=expert, json={"action": "reopen"}).json()["data"]["status"] == "pending"
    new = client.post(url, headers=expert, json={"slide": 0})
    assert new.status_code == 201 and new.json()["data"]["pairing"] == "manual"
    assert client.post(url, headers=expert, json={"slide": 9}).status_code == 404
    other = f"{URL}/{uuid.uuid4()}/items/{ready['items'][0]['id']}"
    assert client.post(other, headers=expert, json={"action": "reject"}).status_code == 404


# ---------- Xuất ----------

def test_export(client, expert, ready):
    base, item = f"{URL}/{ready['id']}", f"{URL}/{ready['id']}/items/{ready['items'][0]['id']}"
    assert client.get(f"{base}/export.zip", headers=expert).status_code == 409
    client.put(f"{base}/items/{ready['items'][1]['id']}", headers=expert, json={"ede": "Hjan", "vi": "=1+1"})
    client.post(item, headers=expert, json={"action": "approve"})
    table = client.get(f"{base}/export.csv", headers=expert).content
    assert table.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(table.decode("utf-8-sig"))))
    assert [(r["ede"], r["vi"], r["status"]) for r in rows] == [("Adiê hjan", "Trời mưa", "approved"), ("Hjan", "'=1+1",
                                                                                                        "pending")]
    with zipfile.ZipFile(io.BytesIO(client.get(f"{base}/export.zip", headers=expert).content)) as z:
        records = [json.loads(x) for x in z.read("manifest.jsonl").decode().splitlines()]
        assert len(records) == 1 and records[0]["pipeline"] == {"pipeline": "fake"}
        assert {records[0]["audio_original"], records[0]["audio_cleaned"], "manifest.jsonl", "manifest.csv",
                "checksums.sha256"} == set(z.namelist())


def test_runner_survives_a_database_error(client, expert, monkeypatch):
    real = imports._set

    def broken(*args, **kw):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(imports, "_set", broken)
    upload(client, expert, b"mot")
    while imports.runner._queue.unfinished_tasks:
        time.sleep(0.02)
    monkeypatch.setattr(imports, "_set", real)
    second = upload(client, expert, b"hai").json()["data"]["id"]
    assert wait(client, expert, second, "ready", "failed")["status"] == "ready"
