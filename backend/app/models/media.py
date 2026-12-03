"""File bài giảng quản trị viên tải lên và các mục chữ, giọng đọc trích được từ đó."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base, IdMixin, TimestampMixin
from .speech import REVIEW_STATUS

IMPORT_STATUS = ("queued", "running", "ready", "failed", "cancelled")


class MediaImport(IdMixin, TimestampMixin, Base):
    """File nằm ở STORAGE_DIR/imports/<id>/. Bảng này chỉ giữ thông tin và kết quả phân tích."""
    __tablename__ = "media_imports"
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)  # cùng nội dung thì không xử lý lại
    size_bytes: Mapped[int] = mapped_column(Integer)
    source: Mapped[str | None] = mapped_column(String(500))  # link hoặc ghi chú nguồn
    license: Mapped[str | None] = mapped_column(String(120))
    consent: Mapped[bool] = mapped_column(Boolean, default=False)  # người nói cho phép dùng giọng để train
    status: Mapped[str] = mapped_column(Enum(*IMPORT_STATUS, name="media_import_status", native_enum=False),
                                        default="queued", index=True)
    step: Mapped[str | None] = mapped_column(String(20))
    progress: Mapped[float | None] = mapped_column(Float)  # 0–1 trong bước đang chạy
    error: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float | None] = mapped_column(Float)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=False)
    slides: Mapped[list] = mapped_column(JSON, default=list)
    speech: Mapped[list] = mapped_column(JSON, default=list)  # vùng có tiếng [[đầu, cuối]], không phải ranh giới từ
    versions: Mapped[dict] = mapped_column(JSON, default=dict)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


class MediaItem(IdMixin, TimestampMixin, Base):
    """Một cụm Ê Đê. Chữ OCR thô và đề xuất của máy giữ nguyên, bản người duyệt sửa nằm ở ede, vi, start_s, end_s."""
    __tablename__ = "media_items"
    __table_args__ = (CheckConstraint("(start_s IS NULL) = (end_s IS NULL) AND (start_s IS NULL OR end_s > start_s)",
                                      name="media_item_span"),)
    import_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("media_imports.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    slide: Mapped[int | None] = mapped_column(Integer)
    ocr_text: Mapped[str | None] = mapped_column(Text)  # trống: người duyệt tự thêm mục
    ocr_conf: Mapped[float | None] = mapped_column(Float)
    ede_suggested: Mapped[str | None] = mapped_column(Text)
    vi_suggested: Mapped[str | None] = mapped_column(Text)
    pairing: Mapped[str] = mapped_column(String(12), default="none")  # inline, columns, stacked, none, manual
    hits: Mapped[list] = mapped_column(JSON, default=list)  # các lần máy nghe thấy cụm này: [{start, end, score}]
    ede: Mapped[str] = mapped_column(Text, default="")
    vi: Mapped[str] = mapped_column(Text, default="")
    start_s: Mapped[float | None] = mapped_column(Float)
    end_s: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(Enum(*REVIEW_STATUS, name="media_item_status", native_enum=False),
                                        default="pending", index=True)
    clip_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("audio_clips.id", ondelete="SET NULL"))
    suggestion_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("suggestions.id", ondelete="SET NULL"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
