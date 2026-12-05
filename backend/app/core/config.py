"""Cấu hình đọc từ biến môi trường (file backend/.env nếu có). Không ghi secret vào code."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent


def _load_env_file() -> None:
    env = BACKEND / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_env_file()


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    env: str = _env("HRIAM_ENV", "development")
    # SQLite cho phát triển; production đặt postgresql+psycopg://user:pass@host/db
    database_url: str = _env("DATABASE_URL", f"sqlite:///{BACKEND / 'hriam.db'}")
    secret_key: str = _env("SECRET_KEY", "")
    phone_hmac_key: str = _env("PHONE_HMAC_KEY", "")
    phone_hmac_key_version: str = _env("PHONE_HMAC_KEY_VERSION", "v1")
    access_token_minutes: int = int(_env("ACCESS_TOKEN_MINUTES", "15"))
    refresh_token_days: int = int(_env("REFRESH_TOKEN_DAYS", "14"))
    cors_origins: list[str] = field(default_factory=lambda: [o for o in _env(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o])
    cookie_secure: bool = _env("COOKIE_SECURE", "false").lower() == "true"
    storage_dir: Path = Path(_env("STORAGE_DIR", str(BACKEND / "storage")))
    models_dir: Path = Path(_env("MODELS_DIR", str(ROOT / "models")))
    runs_dir: Path = Path(_env("RUNS_DIR", str(ROOT / "runs")))
    # Repo mô hình riêng tư trên Hugging Face (vd. ten-ban/hriam-models); tải về models_dir khi khởi động nếu thiếu
    hf_model_repo: str = _env("HF_MODEL_REPO", "")
    mt_preload: bool = _env("MT_PRELOAD", "false").lower() == "true"
    # Chạy sau proxy (Vercel rewrite, Hugging Face): lấy IP người dùng từ X-Forwarded-For
    trust_proxy: bool = _env("TRUST_PROXY", "false").lower() == "true"
    model_ede2vi: str = _env("MODEL_EDE2VI", "")
    model_vi2ede: str = _env("MODEL_VI2EDE", "")
    mt_enabled: bool = _env("MT_ENABLED", "true").lower() == "true"
    mt_beams: int = int(_env("MT_BEAMS", "4"))
    max_translate_chars: int = int(_env("MAX_TRANSLATE_CHARS", "1000"))
    # Đọc chữ Ê Đê (scripts/ede_tts.py): cách đọc luôn có; âm thanh cần mô hình TTS (tải từ Hugging Face lần đầu)
    tts_enabled: bool = _env("TTS_ENABLED", "true").lower() == "true"
    tts_rate: float = float(_env("TTS_RATE", "0.85"))
    # Phát và nhận dạng cả mẫu giọng người thật chưa duyệt (có nhãn "chưa duyệt"). false: chỉ dùng mẫu đã duyệt
    use_pending_clips: bool = _env("USE_PENDING_CLIPS", "true").lower() == "true"
    # Giọng đọc: thư mục mô hình đã fine-tune hoặc repo Hugging Face. Trống: models/tts-ede nếu có, không thì giọng Ba Na
    tts_model: str = _env("TTS_MODEL", "")
    tts_preload: bool = _env("TTS_PRELOAD", "false").lower() == "true"  # nạp sẵn khi khởi động (lần đầu mất ~45 s)
    max_tts_chars: int = int(_env("MAX_TTS_CHARS", "300"))
    # Gemini (tuỳ chọn, gửi văn bản ra ngoài). MT_PROVIDER: local | auto (local trước, lỗi/thiếu thì Gemini) | gemini
    mt_provider: str = _env("MT_PROVIDER", "auto").lower()
    gemini_api_key: str = _env("GEMINI_API_KEY", "")
    gemini_model: str = _env("GEMINI_MODEL", "gemini-4-hydrogen")
    gemini_timeout_ms: int = int(_env("GEMINI_TIMEOUT_MS", "30000"))
    # Mức "suy nghĩ" của Gemini: minimal | low | medium | high. Để trống = mặc định của model. Thấp hơn thì nhanh hơn.
    gemini_thinking_level: str = _env("GEMINI_THINKING_LEVEL", "")
    # Nghe tiếng Ê Đê (scripts/ede_ctc.py): chọn câu khớp nhất trong từ điển, không ghi lại được câu bất kỳ
    asr_enabled: bool = _env("ASR_ENABLED", "true").lower() == "true"
    asr_preload: bool = _env("ASR_PRELOAD", "false").lower() == "true"
    max_audio_seconds: int = int(_env("MAX_AUDIO_SECONDS", "15"))
    # Trích dữ liệu từ file tải lên ở trang quản trị (scripts/media_import.py), dung lượng tối đa mỗi file
    max_import_mb: int = int(_env("MAX_IMPORT_MB", "1024"))
    # LLM cho trợ lý và gợi ý từ đồng nghĩa: API tương thích OpenAI. Trống mà có GEMINI_API_KEY thì dùng Gemini
    llm_base_url: str = _env("LLM_BASE_URL", "https://api.openai.com/v1")
    llm_api_key: str = _env("LLM_API_KEY", "")
    llm_model: str = _env("LLM_MODEL", "")
    llm_fallback_model: str = _env("LLM_FALLBACK_MODEL", "")  # cùng nhà cung cấp, dùng khi mô hình chính quá tải hoặc hết hạn mức
    llm_timeout_s: float = float(_env("LLM_TIMEOUT_S", "20"))
    # Mô hình Hriăm cho trợ lý: máy chủ tương thích OpenAI chạy trong dự án (vd. llama-server). Trống = không có
    hriam_llm_url: str = _env("HRIAM_LLM_URL", "")
    hriam_llm_model: str = _env("HRIAM_LLM_MODEL", "hriam")
    hriam_llm_timeout_s: float = float(_env("HRIAM_LLM_TIMEOUT_S", "120"))  # chạy trên CPU nên chậm hơn nhiều
    # Langfuse tự host (tuỳ chọn): để trống thì chỉ lưu truy vết trong bảng agent_turns
    langfuse_host: str = _env("LANGFUSE_HOST", "")
    langfuse_public_key: str = _env("LANGFUSE_PUBLIC_KEY", "")
    langfuse_secret_key: str = _env("LANGFUSE_SECRET_KEY", "")
    moderation_policy_version: str = _env("MODERATION_POLICY_VERSION", "2026.11-rules-v1")


settings = Settings()

if not settings.secret_key or not settings.phone_hmac_key:
    if settings.env == "production":
        raise RuntimeError("Thiếu SECRET_KEY hoặc PHONE_HMAC_KEY trong môi trường production.")
    # Dev: khoá ngẫu nhiên mỗi lần chạy (đăng nhập mất khi khởi động lại). Đặt trong backend/.env để giữ.
    object.__setattr__(settings, "secret_key", settings.secret_key or secrets.token_urlsafe(48))
    object.__setattr__(settings, "phone_hmac_key", settings.phone_hmac_key or secrets.token_urlsafe(48))
