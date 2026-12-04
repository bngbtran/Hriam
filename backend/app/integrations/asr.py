"""Nghe tiếng Ê Đê: xếp hạng các câu trong danh sách (từ điển, câu ví dụ, câu trong bài giảng) theo mức khớp với audio.

Chưa phải nhận dạng câu bất kỳ: câu không có trong danh sách sẽ ra câu gần giống nhất. Vì vậy giao diện luôn đưa vài
lựa chọn để người nói xác nhận, không tự gửi đi. Audio chỉ xử lý trong bộ nhớ, không lưu.
"""
from __future__ import annotations

import io
import sys
import threading
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import ROOT, settings
from ..core.errors import AppError
from ..models import AudioClip
from ..services import clips
from ..services.lexicon import term_index
from .loading import LOAD_LOCK

sys.path.insert(0, str(ROOT / "scripts"))
import ede_ctc  # noqa: E402

MAX_WORDS = 12


@dataclass
class AsrInfo:
    available: bool
    version: str = "mms-300m-ctc + danh sách câu"
    license: str = "CC-BY-NC-4.0 (MMS)"
    sends_data_externally: bool = False
    limits: str = f"Tối đa {settings.max_audio_seconds} giây; chỉ nhận ra câu có trong từ điển và câu ví dụ"


class AsrAdapter:
    def __init__(self) -> None:
        self._listener = None
        self._lock = threading.Lock()
        self._phrases: list[tuple[str, str, bool]] = []
        self._version = None

    def info(self) -> AsrInfo:
        return AsrInfo(available=settings.asr_enabled)

    def phrases(self, db: Session) -> list[tuple[str, str, bool]]:
        """(câu Ê Đê, nghĩa, đã duyệt chưa), không trùng. Câu đã duyệt được ưu tiên."""
        term_index.ensure(db)
        rows = db.execute(select(func.coalesce(AudioClip.text, AudioClip.text_suggested), AudioClip.text_vi, AudioClip.status)
                          .where(AudioClip.status.in_(clips.usable_statuses()))).all()
        version = (term_index.version, len(rows), sum(status == "approved" for *_, status in rows))
        if version != self._version:
            seen: dict[str, tuple[str, str, bool]] = {}
            for ede, vi, status in rows:
                if status == "approved":
                    seen.setdefault(ede.lower(), (ede, vi or "", True))
            for items in term_index.ede.values():
                for i in items:
                    if i["status"] == "verified":
                        seen.setdefault(i["form"].lower(), (i["form"], i["text"], True))
            for _, _, ede, vi, _ in term_index.examples:
                if len(ede.split()) <= MAX_WORDS:
                    seen.setdefault(ede.lower(), (ede, vi, True))
            for ede, vi, _ in rows:
                seen.setdefault(ede.lower(), (ede, vi or "", False))
            self._phrases, self._version = list(seen.values()), version
        return self._phrases

    @staticmethod
    def decode(data: bytes):
        """WAV bất kỳ tần số -> float32 mono 16 kHz."""
        import numpy as np
        import soundfile as sf
        try:
            audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        except Exception as exc:
            raise AppError(422, "BAD_AUDIO", "Không đọc được âm thanh. Cần file WAV.") from exc
        audio = audio.mean(axis=1)
        seconds = len(audio) / rate
        if seconds > settings.max_audio_seconds:
            raise AppError(413, "AUDIO_TOO_LONG", f"Mỗi lượt nói tối đa {settings.max_audio_seconds} giây.")
        if seconds < 0.3 or float(np.abs(audio).max(initial=0)) < 0.01:
            raise AppError(422, "NO_SPEECH", "Không nghe thấy giọng nói, hãy thử lại.")
        if rate != ede_ctc.SR:
            n = int(seconds * ede_ctc.SR)
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        return audio

    def _load(self) -> None:
        """Gọi khi đang giữ self._lock."""
        if self._listener is None:
            with LOAD_LOCK:
                self._listener = ede_ctc.Listener()

    def recognize(self, db: Session, data: bytes, top: int = 5) -> dict:
        audio = self.decode(data)
        phrases = self.phrases(db)
        with self._lock:
            self._load()
            logp = self._listener.logp(ede_ctc.with_silence(audio))
        ranked = ede_ctc.rank(logp, [p for p, *_ in phrases], top)
        return {"heard": ede_ctc.greedy(logp),
                "candidates": [dict(zip(("text", "vi", "reviewed"), phrases[i])) | {"confidence": c} for i, c in ranked]}


asr = AsrAdapter()


def init() -> None:
    import logging
    if settings.asr_enabled and settings.asr_preload:
        try:
            with asr._lock:
                asr._load()
        except Exception:
            logging.getLogger("hriam.asr").exception("Không nạp được mô hình nghe")
