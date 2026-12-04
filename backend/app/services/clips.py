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
    """Đồng bộ mẫu giọng theo manifest: mẫu chưa duyệt theo lần cắt mới, mẫu đã duyệt hay bị loại giữ nguyên."""
    known = {c.path: c for c in db.scalars(select(AudioClip))}
    rows = {r["path"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
    report = {"imported": 0, "updated": 0, "removed": 0, "kept_reviewed": 0}
    for key, row in rows.items():
        clip = known.get(key)
        if clip and clip.status != "pending":
            report["kept_reviewed"] += 1
            continue
        if not clip:
            clip = AudioClip(path=key)
            db.add(clip)
        report["updated" if key in known else "imported"] += 1
        clip.text_suggested, clip.text_vi = row["text"], row.get("vi") or None
        clip.start_s, clip.end_s, clip.aligned_score = row["start"], row["end"], row.get("score")
        clip.source_video, clip.license = row.get("source") or row["video_id"], row.get("license")
        clip.consent = row.get("consent") is True
    for key, clip in known.items():
        if key not in rows and clip.status == "pending" and rows:  # manifest rỗng thì không xoá gì
            db.delete(clip)
            report["removed"] += 1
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
