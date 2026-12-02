"""Từ điển nguồn được coi là đã duyệt (docs/decisions.md D5), và ràng buộc của các bảng đề xuất, clip, lượt duyệt."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal
from app.models import AudioClip, CorpusExample, LexicalEntry, LexicalSense, Review, Source, Suggestion
from app.services.seed import import_dictionary

from .conftest import make_user


@pytest.fixture
def dictionary(tmp_path):
    entries = [("e1", "Nao", "đi"), ("e2", "Êbat", "đi"), ("e3", "Pĭt", "ngủ")]
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"entries": [
        {"id": i, "book_page": 1, "headword": w, "senses": [{"gloss_vi": g, "examples": [{"ede": w, "vi": g}]}]}
        for i, w, g in entries]}), encoding="utf-8")
    return path


def _translate(client, text, lang):
    body = {"text": text, "source_language": lang}
    return client.post("/api/v1/translations", json=body).json()["data"]


def test_imported_dictionary_is_approved_but_not_called_expert(client, dictionary):
    with SessionLocal() as db:
        assert import_dictionary(db, dictionary)["imported"] == 3
        db.commit()
        senses = db.scalars(select(LexicalSense).where(LexicalSense.definition_vi.in_(["đi", "ngủ"]))).all()
        assert {(s.status, s.verification_level) for s in senses} == {("verified", "team_approved")}
        assert set(db.scalars(select(CorpusExample.verification_status))) == {"team_approved"}
    d = _translate(client, "Pĭt", "ede")
    assert (d["translated_text"], d["translation_status"]) == ("ngủ", "dictionary_approved")


def test_ambiguous_word_returns_every_approved_entry(client, dictionary):
    with SessionLocal() as db:
        import_dictionary(db, dictionary)
        db.commit()
    assert set(_translate(client, "đi", "vi")["translated_text"].split("; ")) == {"Nao", "Êbat"}


def test_reimport_promotes_old_drafts_only_from_the_dictionary(client, dictionary):
    with SessionLocal() as db:
        src = db.scalar(select(Source).where(Source.code == "tudien-ede-viet"))
        other = db.scalar(select(Source).where(Source.code == "community"))
        entry = db.scalar(select(LexicalEntry))
        for source, text in ((src, "cũ"), (other, "cộng đồng")):
            db.add(LexicalSense(entry_id=entry.id, definition_vi=text, definition_vi_key=text, source_id=source.id))
        db.commit()
        assert import_dictionary(db, dictionary)["promoted"] == 1
        db.commit()
        db.expire_all()
        status = {s.definition_vi: s.status for s in db.scalars(select(LexicalSense))}
        assert (status["cũ"], status["cộng đồng"]) == ("verified", "draft")


def _rejects(row):
    with SessionLocal() as db:
        db.add(row)
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize("url", [None, "", "   "])
def test_suggestion_without_source_is_rejected_by_database(client, url):
    _rejects(Suggestion(vi_word="đi", candidate_ede="Nao", source_url=url))


def test_review_needs_exactly_one_target_and_text_when_corrected(client):
    user = make_user(client, "nguoiduyet")
    with SessionLocal() as db:
        from app.models import User
        uid = db.scalar(select(User.id).where(User.username == "nguoiduyet"))
        s = Suggestion(vi_word="đi", candidate_ede="Nao", source_url="https://example.org/nao")
        clip = AudioClip(path="a.wav", start_s=0, end_s=1, source_video="v")
        db.add_all([s, clip])
        db.commit()
        db.add(Review(suggestion_id=s.id, reviewer_id=uid, decision="corrected", correction="Êbat"))
        db.commit()
        assert clip.consent is False and clip.status == "pending"
    assert user
    _rejects(Review(reviewer_id=uid, decision="correct"))
    _rejects(Review(suggestion_id=s.id, clip_id=clip.id, reviewer_id=uid, decision="correct"))
    _rejects(Review(clip_id=clip.id, reviewer_id=uid, decision="corrected"))


def test_migrations_match_models(tmp_path):
    """Alembic dựng từ đầu phải ra đúng cấu trúc của model."""
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext

    from app.core import db as core_db
    from app.core.config import BACKEND

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    engine = core_db.make_engine(f"sqlite:///{tmp_path / 'm.db'}")
    original, core_db.engine = core_db.engine, engine
    try:
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            # compare_type=False: enum không native và VARCHAR lưu như nhau
            context = MigrationContext.configure(conn, opts={"compare_type": False})
            assert compare_metadata(context, core_db.Base.metadata) == []
        command.downgrade(cfg, "0002")
        command.upgrade(cfg, "head")
    finally:
        core_db.engine = original
        engine.dispose()
