"""Trợ lý Hriăm, và trang duyệt của người bản ngữ: đề xuất từ, clip giọng nói, câu hỏi được chuyển tới."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import ratelimit
from ...core.db import get_db
from ...core.deps import audit, client_key, current_user, notify, optional_user, paginate, require
from ...core.errors import AppError, not_found, ok
from ...models import AgentTurn, AudioClip, ExpertQuestion, Suggestion, User
from ...schemas.requests import AgentFeedbackIn, AskIn, ExpertAnswerIn, NativeReviewIn, SuggestIn
from ...integrations.llm import CHOICES, llm
from ...services import agent, clips, suggestions

router = APIRouter(tags=["assistant"])
review_router = APIRouter(prefix="/review", tags=["native-review"])


@router.post("/assistant/ask")
def ask(body: AskIn, request: Request, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    ratelimit.check("agent", client_key(request, user))
    if not body.question.strip():
        raise AppError(422, "EMPTY_TEXT", "Hãy nhập câu hỏi.")
    result = agent.ask(db, user, body.question, body.session_id, body.choice.model_dump() if body.choice else None,
                       body.model)
    db.commit()
    return ok(result)


@router.get("/assistant/models")
def models():
    """Mô hình nào dùng được cho trợ lý, để giao diện bật/tắt nút chọn Gemini ↔ Hriăm."""
    found = {name: llm.status(name) for name in CHOICES}
    return ok({"default": next((n for n in CHOICES if found[n]["available"]), None), **found})


@router.get("/assistant/sessions")
def my_sessions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return ok(agent.sessions(db, user))


@router.get("/assistant/sessions/{session_id}")
def session_turns(session_id: uuid.UUID, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Khách chỉ mở được cuộc trò chuyện của khách, và phải biết mã ngẫu nhiên của nó (trình duyệt tự nhớ)."""
    return ok(agent.session_turns(db, user, str(session_id)))


@router.post("/assistant/feedback")
def feedback(body: AgentFeedbackIn, request: Request, user: User | None = Depends(optional_user),
             db: Session = Depends(get_db)):
    ratelimit.check("feedback", client_key(request, user))
    agent.feedback(db, body.trace_id, body.helpful)
    db.commit()
    return ok({"saved": True})


# ---------- Duyệt của người bản ngữ ----------

@review_router.get("/summary")
def summary(_: User = Depends(require("lexicon.review")), db: Session = Depends(get_db)):
    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where))
    routes = dict(db.execute(select(AgentTurn.route, func.count()).group_by(AgentTurn.route)).all())
    return ok({"suggestions": suggestions.acceptance(db),
               "clips": dict(db.execute(select(AudioClip.status, func.count()).group_by(AudioClip.status)).all()),
               "questions_open": count(ExpertQuestion, ExpertQuestion.status == "open"),
               "assistant": {"routes": routes, "up": count(AgentTurn, AgentTurn.score == 1),
                             "down": count(AgentTurn, AgentTurn.score == 0)}})


@review_router.get("/suggestions")
def list_suggestions(status: str = "pending", cursor: str | None = None, limit: int = 20,
                     _: User = Depends(require("lexicon.review")), db: Session = Depends(get_db)):
    stmt = select(Suggestion).where(Suggestion.status == status).order_by(Suggestion.created_at.desc(), Suggestion.id)
    rows, nxt = paginate(db, stmt, cursor, limit)
    return ok([suggestions.view(s) for s in rows], extra_meta={"next_cursor": nxt})


@review_router.post("/suggestions/generate")
def generate(body: SuggestIn, request: Request, user: User = Depends(require("lexicon.review")),
             db: Session = Depends(get_db)):
    ratelimit.check("suggest", client_key(request, user))
    result = suggestions.generate(db, user, body.vi_word, body.synonyms)
    db.commit()
    return ok(result, 201)


@review_router.post("/suggestions/{suggestion_id}")
def review_suggestion(suggestion_id: uuid.UUID, body: NativeReviewIn, user: User = Depends(require("lexicon.approve")),
                      db: Session = Depends(get_db)):
    row = suggestions.review(db, user, suggestion_id, body.decision, body.correction)
    db.commit()
    return ok(suggestions.view(row))


@review_router.get("/clips")
def list_clips(status: str = "pending", cursor: str | None = None, limit: int = 20,
               _: User = Depends(require("lexicon.review")), db: Session = Depends(get_db)):
    stmt = select(AudioClip).where(AudioClip.status == status).order_by(AudioClip.aligned_score.desc(), AudioClip.path)
    rows, nxt = paginate(db, stmt, cursor, limit)
    return ok([clips.view(c) for c in rows], extra_meta={"next_cursor": nxt})


@review_router.get("/clips/{clip_id}/audio", response_class=FileResponse)
def clip_audio(clip_id: uuid.UUID, _: User = Depends(require("lexicon.review")), db: Session = Depends(get_db)):
    clip = db.get(AudioClip, clip_id)
    if not clip:
        raise not_found()
    return FileResponse(clips.audio_file(clip), media_type="audio/wav")


@review_router.post("/clips/{clip_id}")
def review_clip(clip_id: uuid.UUID, body: NativeReviewIn, user: User = Depends(require("lexicon.approve")),
                db: Session = Depends(get_db)):
    clip = clips.review(db, user, clip_id, body.decision, body.correction)
    db.commit()
    return ok(clips.view(clip))


@review_router.get("/questions")
def list_questions(status: str = "open", cursor: str | None = None, limit: int = 20,
                   _: User = Depends(require("lexicon.review")), db: Session = Depends(get_db)):
    stmt = select(ExpertQuestion).where(ExpertQuestion.status == status).order_by(ExpertQuestion.created_at.desc())
    rows, nxt = paginate(db, stmt, cursor, limit)
    return ok([{"id": str(q.id), "question": q.question, "status": q.status, "answer": q.answer,
                "created_at": q.created_at} for q in rows], extra_meta={"next_cursor": nxt})


@review_router.post("/questions/{question_id}")
def answer_question(question_id: uuid.UUID, body: ExpertAnswerIn, user: User = Depends(require("lexicon.approve")),
                    db: Session = Depends(get_db)):
    q = db.get(ExpertQuestion, question_id)
    if not q:
        raise not_found()
    if q.status != "open":
        raise AppError(409, "ALREADY_REVIEWED", "Câu hỏi này đã được xử lý.")
    text = (body.answer or "").strip()
    q.status, q.answer, q.answered_by = ("answered" if text else "dismissed"), text or None, user.id
    if text and q.asked_by:
        notify(db, q.asked_by, "assistant", "Người bản ngữ đã trả lời câu hỏi của bạn", f"“{q.question}” → {text}", "/assistant")
    audit(db, user, f"expert_question.{q.status}", "expert_question", q.id)
    db.commit()
    return ok({"id": str(q.id), "status": q.status})
