"""Nói và nghe tiếng Ê Đê: cách đọc (chữ), âm thanh (WAV), nhận dạng câu trong danh sách."""
from __future__ import annotations

import time
import unicodedata

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ...core import ratelimit
from ...core.config import settings
from ...core.db import get_db
from ...core.deps import client_key, optional_user
from ...core.ede_alphabet import is_valid_ede
from ...core.errors import AppError, ok
from ...core.metrics import SPEECH
from ...integrations.asr import asr
from ...integrations.tts import tts
from ...models import User
from ...services import clips

router = APIRouter(tags=["speech"])


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text).strip()
    if not text:
        raise AppError(422, "EMPTY_TEXT", "Hãy nhập chữ Ê Đê cần đọc.")
    if len(text) > settings.max_tts_chars:
        raise AppError(413, "TEXT_TOO_LONG", f"Tối đa {settings.max_tts_chars} ký tự mỗi lần đọc.")
    return text


@router.get("/speech/capabilities")
def capabilities():
    """Phiên bản, giọng, giấy phép, giới hạn của bộ đọc và bộ nghe."""
    return ok({"tts": vars(tts.info()), "asr": vars(asr.info())})


@router.get("/speech/pronounce")
def pronounce(text: str = Query(..., description="chữ Ê Đê"), db: Session = Depends(get_db)):
    """Cách đọc gần đúng bằng chữ tiếng Việt, và giọng sẽ dùng khi phát âm thanh."""
    text = _clean(text)
    info = tts.info()
    clip = clips.recording_of(db, text)
    human, reviewed = clip is not None, clip is not None and clip.status == "approved"
    voice = "Người bản ngữ đọc" + ("" if reviewed else " (chưa duyệt)") if human else info.voice
    return ok(tts.reading(text) | {"audio_available": human or info.available, "human": human,
                                   "reviewed": reviewed, "voice": voice, "version": info.version})


@router.get("/speech/pronounce.wav", response_class=Response)
def pronounce_wav(request: Request, text: str = Query(..., description="chữ Ê Đê"),
                  user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Âm thanh của câu Ê Đê: bản ghi người thật nếu có, không thì giọng máy."""
    text = _clean(text)
    start = time.perf_counter()
    if clip := clips.recording_of(db, text):
        SPEECH.labels("tts", "human").observe(time.perf_counter() - start)
        voice = "human" if clip.status == "approved" else "human-unreviewed"
        return FileResponse(clips.audio_file(clip), media_type="audio/wav", headers={"X-Voice": voice})
    if not settings.tts_enabled:
        raise AppError(503, "TTS_DISABLED", "Chức năng đọc thành tiếng đang tắt.")
    if not is_valid_ede("".join(c for c in text if not c.isdigit())):
        raise AppError(422, "INVALID_EDE", "Câu có ký tự không thuộc bảng chữ Ê Đê.")
    ratelimit.check("tts", client_key(request, user))
    try:
        data = tts.wav(text)
    except Exception as exc:  # lỗi mô hình không làm sập API
        raise AppError(502, "TTS_UNAVAILABLE", "Bộ đọc đang lỗi, vui lòng thử lại.") from exc
    SPEECH.labels("tts", "machine").observe(time.perf_counter() - start)
    return Response(data, media_type="audio/wav", headers={"X-Voice": "machine", "Cache-Control": "public, max-age=3600"})


@router.post("/speech/recognize")
async def recognize(request: Request, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Thân request là file WAV. Trả vài câu khớp nhất để người nói chọn; audio không được lưu."""
    if not settings.asr_enabled:
        raise AppError(503, "ASR_DISABLED", "Chức năng nghe tiếng Ê Đê đang tắt.")
    ratelimit.check("asr", client_key(request, user))
    limit = settings.max_audio_seconds * 48000 * 2 + 1024  # WAV 48 kHz, 16-bit, mono
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise AppError(413, "AUDIO_TOO_LONG", f"Mỗi lượt nói tối đa {settings.max_audio_seconds} giây.")
    start = time.perf_counter()
    try:
        result = await run_in_threadpool(asr.recognize, db, bytes(body))
    except AppError:
        raise
    except Exception as exc:
        raise AppError(502, "ASR_UNAVAILABLE", "Bộ nghe đang lỗi, vui lòng thử lại.") from exc
    SPEECH.labels("asr", "machine").observe(time.perf_counter() - start)
    return ok(result | {"seconds": round(time.perf_counter() - start, 2)})
