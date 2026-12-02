"""Đọc chữ Ê Đê: cách đọc (chữ) và âm thanh (WAV)."""
from __future__ import annotations

import unicodedata

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ...core import ratelimit
from ...core.config import settings
from ...core.deps import client_key, optional_user
from ...core.errors import AppError, ok
from ...integrations.tts import tts
from ...models import User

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
    """Phiên bản, giọng, giấy phép, giới hạn của bộ đọc."""
    return ok(vars(tts.info()))


@router.get("/speech/pronounce")
def pronounce(text: str = Query(..., description="chữ Ê Đê")):
    """Cách đọc theo chính tả tiếng Việt, ví dụ Kbâo -> cơ-bâu. Không cần mô hình."""
    text = _clean(text)
    info = tts.info()
    return ok(tts.reading(text) | {"audio_available": info.available, "voice": info.voice, "version": info.version})


@router.get("/speech/pronounce.wav", response_class=Response)
def pronounce_wav(request: Request, text: str = Query(..., description="chữ Ê Đê"),
                  user: User | None = Depends(optional_user)):
    """Âm thanh WAV của câu Ê Đê (giọng máy, gần đúng)."""
    text = _clean(text)
    if not settings.tts_enabled:
        raise AppError(503, "TTS_DISABLED", "Chức năng đọc thành tiếng đang tắt.")
    ratelimit.check("tts", client_key(request, user))
    try:
        data = tts.wav(text)
    except Exception as exc:  # lỗi mô hình không làm sập API
        raise AppError(502, "TTS_UNAVAILABLE", "Bộ đọc đang lỗi, vui lòng thử lại.") from exc
    return Response(data, media_type="audio/wav", headers={"Cache-Control": "public, max-age=86400"})
