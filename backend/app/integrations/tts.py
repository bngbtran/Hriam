"""Adapter đọc chữ Ê Đê (docs/02 §4): cách đọc theo chính tả tiếng Việt + giọng đọc MMS-TTS.

Logic chuyển chữ nằm ở scripts/ede_tts.py (dùng chung với dòng lệnh). Adapter công bố phiên bản, giấy phép,
giới hạn, như adapter dịch máy. Âm thanh được cache theo câu vì người học hay bấm nghe lại cùng một từ.
"""
from __future__ import annotations

import io
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass

from ..core.config import ROOT, settings

sys.path.insert(0, str(ROOT / "scripts"))
import ede_tts  # noqa: E402

CACHE_SIZE = 256


@dataclass
class TtsInfo:
    available: bool
    version: str = "ede-respell-v0 + facebook/mms-tts-vie"
    voice: str = "Giọng máy tiếng Việt, phát âm gần đúng"
    license: str = "CC-BY-NC-4.0 (MMS-TTS)"
    sends_data_externally: bool = False
    limits: str = f"Tối đa {settings.max_tts_chars} ký tự mỗi lần"


class TtsAdapter:
    def __init__(self) -> None:
        self._speaker = None
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, bytes] = OrderedDict()

    def info(self) -> TtsInfo:
        return TtsInfo(available=settings.tts_enabled)

    @staticmethod
    def reading(text: str) -> dict:
        display, spoken = ede_tts.respell(text)
        return {"text": text, "reading": display, "tts_text": spoken}

    def wav(self, text: str) -> bytes:
        """Âm thanh WAV (16 kHz, PCM 16-bit) của câu Ê Đê."""
        import numpy as np  # noqa: PLC0415
        import soundfile as sf  # noqa: PLC0415
        with self._lock:
            if text in self._cache:
                self._cache.move_to_end(text)
                return self._cache[text]
            if self._speaker is None:
                self._speaker = ede_tts.Speaker(speaking_rate=settings.tts_rate)
            audio = self._speaker.say(text)
            buf = io.BytesIO()
            sf.write(buf, np.clip(audio, -1, 1), self._speaker.sampling_rate, format="WAV", subtype="PCM_16")
            data = buf.getvalue()
            self._cache[text] = data
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return data


tts = TtsAdapter()


def init() -> None:
    """Gọi khi khởi động nếu TTS_PRELOAD=true: nạp mô hình sẵn để người đầu tiên không phải chờ."""
    import logging
    if settings.tts_enabled and settings.tts_preload:
        try:
            tts.wav("a")
        except Exception:
            logging.getLogger("hriam.tts").exception("Không nạp được mô hình TTS")
