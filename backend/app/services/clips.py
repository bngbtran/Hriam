"""Clip giọng Ê Đê: nhập từ manifest, người bản ngữ duyệt lời, xuất dữ liệu train TTS."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import ROOT, settings
from ..core.deps import audit
from ..core.ede_alphabet import is_valid_ede
from ..core.errors import AppError, not_found
from ..core.metrics import REVIEWS
from ..core.text import nfc, search_key
from ..models import AudioClip, Review, User

AUDIO_ROOT = (ROOT / "data" / "speech").resolve()
MANIFEST = AUDIO_ROOT / "tts" / "manifest.jsonl"
DATASET = AUDIO_ROOT / "tts" / "train.jsonl"


def import_manifest(db: Session, path: Path = MANIFEST) -> dict:
    """Thêm clip mới; clip đã có (cùng path) giữ nguyên để không mất kết quả duyệt."""
    known = set(db.scalars(select(AudioClip.path)))
    report = {"imported": 0, "skipped": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["path"] in known:
            report["skipped"] += 1
            continue
        db.add(AudioClip(path=row["path"], text_suggested=row["text"], text_vi=row.get("vi") or None, start_s=row["start"],
                         end_s=row["end"], source_video=row.get("source") or row["video_id"], license=row.get("license"),
                         consent=row.get("consent") is True, aligned_score=row.get("score")))
        report["imported"] += 1
    db.flush()
    return report


def audio_file(clip: AudioClip) -> Path:
    """File âm thanh của clip. Chỉ phục vụ file nằm trong data/speech."""
    path = (ROOT / clip.path).resolve()
    if AUDIO_ROOT not in path.parents or not path.is_file():
        raise not_found("Không tìm thấy file âm thanh.")
    return path


def view(c: AudioClip) -> dict:
    return {"id": str(c.id), "text": c.text, "text_suggested": c.text_suggested, "text_vi": c.text_vi,
            "seconds": round(c.end_s - c.start_s, 2), "source_video": c.source_video, "start_s": c.start_s,
            "aligned_score": c.aligned_score, "status": c.status}


def review(db: Session, reviewer: User, clip_id: uuid.UUID, decision: str, correction: str | None) -> AudioClip:
    clip = db.get(AudioClip, clip_id, with_for_update=True)
    if not clip:
        raise not_found()
    if clip.status != "pending":
        raise AppError(409, "ALREADY_REVIEWED", "Clip này đã được duyệt.")
    text = nfc(correction or "").strip()
    if decision == "corrected" and not is_valid_ede(text):
        raise AppError(422, "INVALID_EDE", "Lời sửa lại phải viết bằng bảng chữ Ê Đê (số viết thành chữ).")
    db.add(Review(clip_id=clip.id, reviewer_id=reviewer.id, decision=decision, correction=text or None))
    clip.status = "rejected" if decision == "wrong" else "approved"
    clip.text = None if decision == "wrong" else text if decision == "corrected" else clip.text_suggested
    REVIEWS.labels("clip", decision).inc()
    audit(db, reviewer, f"clip.{decision}", "audio_clip", clip.id)
    return clip


def usable_statuses() -> list[str]:
    """Trạng thái clip được dùng trên web. Clip bị chấm Sai không bao giờ được dùng."""
    return ["approved", "pending"] if settings.use_pending_clips else ["approved"]


def recording_of(db: Session, text: str) -> AudioClip | None:
    """Bản ghi người thật đọc đúng câu này: ưu tiên clip đã duyệt, rồi clip khớp tốt nhất."""
    key = search_key(text).strip(" .,!?")
    spoken = func.coalesce(AudioClip.text, AudioClip.text_suggested)
    rows = db.scalars(select(AudioClip).where(AudioClip.status.in_(usable_statuses()), func.length(spoken).between(
        len(key) - 3, len(key) + 3)).order_by(AudioClip.status != "approved", AudioClip.aligned_score.desc()))
    return next((c for c in rows if search_key(c.text or c.text_suggested).strip(" .,!?") == key), None)


def export_dataset(db: Session, path: Path = DATASET) -> dict:
    """Clip đã duyệt -> manifest train TTS (path, text, seconds, source)."""
    rows = list(db.scalars(select(AudioClip).where(AudioClip.status == "approved").order_by(AudioClip.path)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as out:
        for c in rows:
            out.write(json.dumps({"path": c.path, "text": c.text, "seconds": round(c.end_s - c.start_s, 2),
                                  "source": c.source_video, "license": c.license, "consent": c.consent},
                                 ensure_ascii=False) + "\n")
    return {"clips": len(rows), "minutes": round(sum(c.end_s - c.start_s for c in rows) / 60, 1), "path": str(path)}
