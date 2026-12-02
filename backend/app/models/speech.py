"""Đề xuất từ đồng nghĩa (Target 1), clip audio (Target 2) và lượt duyệt của người bản ngữ.

Bảng "entries" trong brief chính là lexical_entries + lexical_senses đã có. Đề xuất chỉ vào từ điển sau khi duyệt.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TimestampMixin, utcnow

REVIEW_STATUS = ("pending", "approved", "rejected")


class Suggestion(IdMixin, TimestampMixin, Base):
    """Từ Ê Đê đề xuất cho một từ tiếng Việt. LLM chỉ sinh vi_word; candidate_ede phải có nguồn."""
    __tablename__ = "suggestions"
    __table_args__ = (
        CheckConstraint("length(trim(coalesce(source_url, ''))) > 0 OR source_entry_id IS NOT NULL",
                        name="suggestion_has_source"),
    )
    vi_word: Mapped[str] = mapped_column(Text, index=True)
    vi_origin: Mapped[str | None] = mapped_column(Text)  # từ tiếng Việt gốc mà LLM tìm đồng nghĩa
    candidate_ede: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    source_entry_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("lexical_entries.id"))
    license: Mapped[str | None] = mapped_column(String(120))
    llm_model: Mapped[str | None] = mapped_column(String(120))
    trace_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(Enum(*REVIEW_STATUS, name="suggestion_status", native_enum=False),
                                        default="pending", index=True)


class AudioClip(IdMixin, TimestampMixin, Base):
    __tablename__ = "audio_clips"
    __table_args__ = (CheckConstraint("end_s > start_s", name="clip_end_after_start"),)
    path: Mapped[str] = mapped_column(String(500), unique=True)
    text: Mapped[str | None] = mapped_column(Text)  # lời Ê Đê đã duyệt; trống khi chưa chép
    text_suggested: Mapped[str | None] = mapped_column(Text)  # gợi ý từ OCR/căn khớp
    text_vi: Mapped[str | None] = mapped_column(Text)
    start_s: Mapped[float] = mapped_column(Float)
    end_s: Mapped[float] = mapped_column(Float)
    source_video: Mapped[str] = mapped_column(String(500), index=True)
    license: Mapped[str | None] = mapped_column(String(120))
    consent: Mapped[bool] = mapped_column(Boolean, default=False)  # người nói cho phép dùng giọng để train
    aligned_score: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(Enum(*REVIEW_STATUS, name="clip_status", native_enum=False),
                                        default="pending", index=True)


class Review(IdMixin, Base):
    """Một lượt duyệt (Đúng / Sai / Sửa). Không sửa, không xoá: duyệt lại thì thêm dòng mới."""
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("(suggestion_id IS NULL) <> (clip_id IS NULL)", name="review_one_target"),
        CheckConstraint("decision <> 'corrected' OR length(trim(coalesce(correction, ''))) > 0",
                        name="review_correction_text"),
    )
    suggestion_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("suggestions.id", ondelete="RESTRICT"),
                                                            index=True)
    clip_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("audio_clips.id", ondelete="RESTRICT"),
                                                      index=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="RESTRICT"))
    decision: Mapped[str] = mapped_column(Enum("correct", "wrong", "corrected", name="review_decision",
                                               native_enum=False))
    correction: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
