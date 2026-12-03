"""Lượt hỏi trợ lý (kèm truy vết và đánh giá) và câu hỏi chuyển cho người bản ngữ."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TimestampMixin, utcnow


class AgentTurn(Base):
    __tablename__ = "agent_turns"
    trace_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(String(20), index=True)
    router: Mapped[str] = mapped_column(String(40))  # rules-v2, llm-v2, choice (người dùng chọn nghĩa)
    spans: Mapped[list] = mapped_column(JSON, default=list)
    # phần có cấu trúc của câu trả lời (mục từ, bản dịch, các nghĩa của từ đồng âm) để hiện lại và để hiểu câu nói tiếp
    data: Mapped[dict | None] = mapped_column(JSON)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[int | None] = mapped_column(Integer)  # 1 hữu ích, 0 không hữu ích
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ExpertQuestion(IdMixin, TimestampMixin, Base):
    __tablename__ = "expert_questions"
    question: Mapped[str] = mapped_column(Text)
    asked_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    trace_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(Enum("open", "answered", "dismissed", name="expert_question_status",
                                             native_enum=False), default="open", index=True)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
