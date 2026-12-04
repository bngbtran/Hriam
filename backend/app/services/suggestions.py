"""Mở rộng từ điển Việt -> Ê Đê bằng từ đồng nghĩa TIẾNG VIỆT.

LLM chỉ được đưa ra từ tiếng Việt. Từ Ê Đê luôn lấy từ mục từ điển đã duyệt (của từ gốc) hoặc từ trang web có URL;
không có nguồn thì không tạo đề xuất. Người bản ngữ duyệt xong mới vào từ điển.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import ROOT
from ..core.db import utcnow
from ..core.deps import audit, permissions_of
from ..core.ede_alphabet import is_valid_ede
from ..core.errors import AppError, not_found
from ..core.metrics import REVIEWS
from ..core.text import nfc, search_key
from ..core.tracing import Trace
from ..integrations.llm import LlmError, llm
from ..models import LexicalEntry, LexicalSense, Review, Suggestion, User
from . import crawler
from .lexicon import term_index

PROMPT = """Bạn là người soạn từ điển đồng nghĩa TIẾNG VIỆT. Với từ được cho, liệt kê tối đa 8 từ hoặc cụm từ tiếng Việt
đồng nghĩa, thay thế được cho nó trong câu thông thường. Không lấy từ chỉ liên quan, không lấy từ trái nghĩa.
CHỈ viết tiếng Việt, không viết ngôn ngữ nào khác. Trả JSON: {"synonyms": ["...", "..."]}"""


def validate_candidate(ede: str, source_url: str | None, source_entry_id: uuid.UUID | None) -> str | None:
    """Lý do loại, None nếu hợp lệ."""
    if not (source_url and source_url.strip()) and not source_entry_id:
        return "no_source"
    return None if is_valid_ede(ede) else "invalid_characters"


def approved_forms(db: Session, vi_word: str) -> list[dict]:
    """Các mục từ điển đã duyệt có nghĩa này."""
    term_index.ensure(db)
    seen: dict[str, dict] = {}
    for item in term_index.vi.get(search_key(vi_word), []):
        if item["status"] == "verified":
            seen.setdefault(item["entry_id"], item)
    return list(seen.values())


def synonyms_of(vi_word: str, trace: Trace) -> tuple[list[str], str]:
    with trace.span("synonyms", input=vi_word) as span:
        data, reply = llm.chat_json(PROMPT, [{"role": "user", "content": vi_word}], "synonyms")
        words = [nfc(w).strip() for w in data.get("synonyms") or [] if isinstance(w, str) and 0 < len(w.strip()) <= 60]
        span |= {"reply": reply, "output": words}
        return words[:8], reply.model


def generate(db: Session, actor: User, vi_word: str, synonyms: list[str]) -> dict:
    origin = nfc(vi_word).strip()
    forms = approved_forms(db, origin)
    trace, model = Trace("synonyms", str(actor.id)), None
    if not synonyms:
        if not llm.available():
            raise AppError(503, "LLM_UNAVAILABLE", "Chưa cấu hình LLM. Bạn có thể tự nhập các từ đồng nghĩa.")
        try:
            synonyms, model = synonyms_of(origin, trace)
        except LlmError as exc:
            raise AppError(502, "LLM_ERROR", "LLM đang lỗi, vui lòng thử lại.") from exc
    created, skipped = [], {"known": 0, "no_source": 0, "invalid_characters": 0, "duplicate": 0}
    for word in dict.fromkeys(nfc(w).strip() for w in synonyms if w.strip()):
        if search_key(word) == search_key(origin):
            continue
        known = {search_key(i["text"]) for i in approved_forms(db, word)}
        candidates = [{"ede": f["text"], "source_entry_id": uuid.UUID(f["entry_id"])} for f in forms]
        candidates += crawler.find(word)
        if not candidates:
            skipped["no_source"] += 1
        for c in candidates:
            if search_key(c["ede"]) in known:
                skipped["known"] += 1
                continue
            if reason := validate_candidate(c["ede"], c.get("source_url"), c.get("source_entry_id")):
                skipped[reason] += 1
                continue
            if db.scalar(select(Suggestion.id).where(Suggestion.vi_word == word, Suggestion.candidate_ede == c["ede"])):
                skipped["duplicate"] += 1
                continue
            row = Suggestion(vi_word=word, vi_origin=origin, candidate_ede=c["ede"], source_url=c.get("source_url"),
                             source_entry_id=c.get("source_entry_id"), license=c.get("license"), llm_model=model,
                             trace_id=trace.id)
            db.add(row)
            db.flush()
            created.append(row)
    trace.finish(origin, f"{len(created)} đề xuất", ["target1", model or "manual"], skipped=skipped)
    return {"created": [view(s) for s in created], "skipped": skipped, "trace_id": trace.id}


PAIRS = ROOT / "data" / "speech" / "tts" / "pairs.jsonl"


def import_pairs(db: Session, path: Path = PAIRS) -> dict:
    """Cặp chữ trên slide bài giảng (scripts/speech_spot.py pairs) -> đề xuất chờ duyệt. Chạy lại không tạo trùng."""
    report = {"imported": 0, "skipped": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        vi, ede = nfc(row["vi"]).strip(), nfc(row["ede"]).strip()
        if (not vi or row["in_dictionary"] or validate_candidate(ede, row["source"], None)
                or db.scalar(select(Suggestion.id).where(Suggestion.vi_word == vi, Suggestion.candidate_ede == ede))):
            report["skipped"] += 1
            continue
        db.add(Suggestion(vi_word=vi, candidate_ede=ede, source_url=row["source"], license=row.get("license")))
        db.flush()
        report["imported"] += 1
    return report


def view(s: Suggestion) -> dict:
    return {"id": str(s.id), "vi_word": s.vi_word, "vi_origin": s.vi_origin, "candidate_ede": s.candidate_ede,
            "source_url": s.source_url, "source_entry_id": str(s.source_entry_id) if s.source_entry_id else None,
            "llm_model": s.llm_model, "status": s.status, "created_at": s.created_at}


def review(db: Session, reviewer: User, suggestion_id: uuid.UUID, decision: str, correction: str | None) -> Suggestion:
    s = db.get(Suggestion, suggestion_id, with_for_update=True)
    if not s:
        raise not_found()
    if s.status != "pending":
        raise AppError(409, "ALREADY_REVIEWED", "Đề xuất này đã được duyệt.")
    text = nfc(correction or "").strip()
    if decision == "corrected" and not is_valid_ede(text):
        raise AppError(422, "INVALID_EDE", "Từ sửa lại phải viết bằng bảng chữ Ê Đê.")
    db.add(Review(suggestion_id=s.id, reviewer_id=reviewer.id, decision=decision, correction=text or None))
    s.status = "rejected" if decision == "wrong" else "approved"
    if decision != "wrong":
        _add_to_lexicon(db, reviewer, s, text if decision == "corrected" else s.candidate_ede)
    REVIEWS.labels("suggestion", decision).inc()
    audit(db, reviewer, f"suggestion.{decision}", "suggestion", s.id)
    return s


def _add_to_lexicon(db: Session, reviewer: User, s: Suggestion, ede: str) -> None:
    key = search_key(ede)
    entry = db.get(LexicalEntry, s.source_entry_id) if s.source_entry_id else None
    if not entry or entry.normalized_form != key:
        entry = db.scalar(select(LexicalEntry).where(LexicalEntry.normalized_form == key,
                                                     LexicalEntry.status == "published"))
    if not entry:
        entry = LexicalEntry(canonical_form=ede, normalized_form=key, source_ref=f"suggestion:{s.id}",
                             entry_type="multiword_expression" if " " in ede else "word", notes=s.source_url or "")
        db.add(entry)
        db.flush()
    expert = "lexicon.verify" in permissions_of(reviewer)
    number = db.scalar(select(func.max(LexicalSense.sense_number)).where(LexicalSense.entry_id == entry.id)) or 0
    db.add(LexicalSense(entry_id=entry.id, sense_number=number + 1, definition_vi=s.vi_word, status="verified",
                        definition_vi_key=search_key(s.vi_word), verified_by=reviewer.id, verified_at=utcnow(),
                        verification_level="language_expert" if expert else "team_approved"))
    db.flush()
    term_index.invalidate()


def acceptance(db: Session) -> dict:
    counts = dict(db.execute(select(Review.decision, func.count()).where(Review.suggestion_id.is_not(None))
                             .group_by(Review.decision)).all())
    total = sum(counts.values())
    return {"reviewed": total, "accepted": total - counts.get("wrong", 0),
            "rate": round((total - counts.get("wrong", 0)) / total, 3) if total else None,
            "pending": db.scalar(select(func.count()).select_from(Suggestion).where(Suggestion.status == "pending"))}
