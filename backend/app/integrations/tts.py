"""Adapter đọc chữ Ê Đê. Thứ tự ưu tiên khi phát âm thanh:

1. Bản ghi người thật đã duyệt đọc đúng câu đó (services/clips.py).
2. Mô hình đã fine-tune trên giọng Ê Đê, nếu có thư mục models/tts-ede (hoặc đặt TTS_MODEL).
3. Giọng Ba Na facebook/mms-tts-bdq đọc thẳng chữ Ê Đê: bộ chữ gần đủ, nhưng vẫn là phát âm của tiếng khác.

Cách đọc bằng chữ (reading) lấy từ scripts/ede_tts.py. Âm thanh máy được cache theo câu.
"""
from __future__ import annotations

import io
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass

from ..core.config import ROOT, settings
from .loading import LOAD_LOCK

sys.path.insert(0, str(ROOT / "scripts"))
import ede_tts  # noqa: E402

CACHE_SIZE = 256
BORROWED = "facebook/mms-tts-bdq"


def model_path() -> str:
    if settings.tts_model:
        return settings.tts_model
    tuned = settings.models_dir / "tts-ede"
    return str(tuned) if (tuned / "config.json").exists() else BORROWED


@dataclass
class TtsInfo:
    available: bool
    version: str
    voice: str
    license: str = "CC-BY-NC-4.0 (MMS-TTS)"
    sends_data_externally: bool = False
    limits: str = f"Tối đa {settings.max_tts_chars} ký tự mỗi lần"


class TtsAdapter:
    def __init__(self) -> None:
        self._speaker = None
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, bytes] = OrderedDict()

    def info(self) -> TtsInfo:
        path = model_path()
        borrowed = path == BORROWED
        return TtsInfo(settings.tts_enabled, path if borrowed else path.replace("\\", "/").rsplit("/", 1)[-1],
                       "Giọng máy mượn từ tiếng Ba Na, phát âm chỉ gần đúng" if borrowed else "Giọng máy tiếng Ê Đê")

    @staticmethod
    def reading(text: str) -> dict:
        return {"text": text, "reading": ede_tts.respell(text)}

    def wav(self, text: str) -> bytes:
        """Âm thanh WAV (PCM 16-bit) do máy đọc."""
        import numpy as np
        import soundfile as sf
        with self._lock:
            if text in self._cache:
                self._cache.move_to_end(text)
                return self._cache[text]
            if self._speaker is None:
                with LOAD_LOCK:
                    self._speaker = ede_tts.NativeSpeaker(model_path(), settings.tts_rate)
            audio = self._speaker.say(text)
            buf = io.BytesIO()
            sf.write(buf, np.clip(audio, -1, 1), self._speaker.sampling_rate, format="WAV", subtype="PCM_16")
            self._cache[text] = buf.getvalue()
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return buf.getvalue()


tts = TtsAdapter()


def init() -> None:
    """Gọi khi khởi động nếu TTS_PRELOAD=true: nạp mô hình sẵn để người đầu tiên không phải chờ."""
    import logging
    if settings.tts_enabled and settings.tts_preload:
        try:
            tts.wav("a")
        except Exception:
            logging.getLogger("hriam.tts").exception("Không nạp được mô hình TTS")
