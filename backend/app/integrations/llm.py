"""Gọi LLM qua API tương thích OpenAI (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL).

Không đặt LLM_API_KEY mà có GEMINI_API_KEY thì dùng cổng tương thích OpenAI của Gemini. Không có key nào thì
available() = False và nơi gọi phải tự chạy theo luật; LLM là phần cải thiện, không phải điều kiện để app hoạt động.
Nội dung gửi đi rời khỏi máy chủ: che số điện thoại và email trước.

Trợ lý cho người dùng chọn "gemini" (cấu hình ở trên) hoặc "hriam" (HRIAM_LLM_URL, chạy trong dự án): đặt CHOICE trong
lúc trả lời. Chọn Hriăm mà máy chủ đó lỗi thì trả lời bằng bộ luật, không tự chuyển sang Gemini.
"""
from __future__ import annotations

import json
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass

import httpx

from ..core.config import settings
from ..core.metrics import LLM_TOKENS

GEMINI_OPENAI = "https://generativelanguage.googleapis.com/v1beta/openai"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"(?<!\d)(?:\+?84|0)[\d .-]{8,13}\d(?!\d)")


BUSY = (429, 500, 502, 503, 504)
CHOICES = ("gemini", "hriam")
CHOICE: ContextVar[str | None] = ContextVar("llm_choice", default=None)
# các lần gọi trong lúc trả lời một câu: (tên mô hình, thành công?), để ghi dưới câu trả lời
CALLS: ContextVar[list | None] = ContextVar("llm_calls", default=None)
PING_TTL = 30.0


class LlmError(RuntimeError):
    pass


@dataclass
class Reply:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


def mask_private(text: str) -> str:
    return PHONE.sub("<SỐ ĐIỆN THOẠI>", EMAIL.sub("<EMAIL>", text))


class Llm:
    def __init__(self) -> None:
        self._ping: tuple[float, str | None] = (0.0, None)

    @staticmethod
    def _endpoint() -> tuple[str, str, str]:
        if CHOICE.get() == "hriam":
            url = settings.hriam_llm_url.rstrip("/")
            return url, "local" if url else "", settings.hriam_llm_model
        if settings.llm_api_key:
            return settings.llm_base_url.rstrip("/"), settings.llm_api_key, settings.llm_model
        return GEMINI_OPENAI, settings.gemini_api_key, settings.gemini_model

    def available(self) -> bool:
        return bool(self._endpoint()[1])

    def chat(self, system: str, messages: list[dict], feature: str, as_json: bool = False) -> Reply:
        """messages: [{"role": "user"|"assistant", "content": ...}]. Lỗi mạng hoặc HTTP đều thành LlmError."""
        base, key, model = self._endpoint()
        if not key:
            raise LlmError("Chưa cấu hình LLM")
        body: dict = {"model": model, "messages": [{"role": "system", "content": system}] + [
            {"role": m["role"], "content": mask_private(m["content"])} for m in messages]}
        if as_json:
            body["response_format"] = {"type": "json_object"}
        hriam = CHOICE.get() == "hriam"
        calls = CALLS.get()
        try:
            for name in dict.fromkeys(m for m in (model, None if hriam else settings.llm_fallback_model) if m):
                model = body["model"] = name
                r = httpx.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"},
                               timeout=settings.hriam_llm_timeout_s if hriam else settings.llm_timeout_s)
                if r.status_code not in BUSY:
                    break
            r.raise_for_status()
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            if calls is not None:
                calls.append((model, False))
            raise LlmError(type(exc).__name__) from exc  # không đưa nội dung lỗi ra ngoài: có thể chứa key
        if calls is not None:
            calls.append((model, True))
        usage = data.get("usage") or {}
        reply = Reply(text.strip(), model, usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0)
        LLM_TOKENS.labels(feature, "input").inc(reply.input_tokens)
        LLM_TOKENS.labels(feature, "output").inc(reply.output_tokens)
        return reply

    def status(self, choice: str) -> dict:
        """Mô hình `choice` có dùng được không, và vì sao không, để giao diện làm mờ nút."""
        token = CHOICE.set(choice)
        try:
            base, key, model = self._endpoint()
        finally:
            CHOICE.reset(token)
        reason = None
        if not key:
            reason = "Máy chủ chưa chạy mô hình Hriăm (chưa đặt HRIAM_LLM_URL)." if choice == "hriam" else \
                "Máy chủ chưa cấu hình GEMINI_API_KEY."
        elif choice == "hriam":
            reason = self._hriam_down(base)
        return {"available": reason is None, "model": model if reason is None else None, "reason": reason,
                "sends_data_externally": choice == "gemini"}

    def _hriam_down(self, base: str) -> str | None:
        """Hỏi máy chủ mô hình Hriăm còn chạy không; nhớ kết quả 30 giây để không hỏi mỗi lần tải trang."""
        checked, reason = self._ping
        if time.monotonic() - checked < PING_TTL:
            return reason
        try:
            httpx.get(f"{base}/models", timeout=2).raise_for_status()
            reason = None
        except httpx.HTTPError:
            reason = "Máy chủ mô hình Hriăm đang tắt hoặc không phản hồi."
        self._ping = (time.monotonic(), reason)
        return reason

    def chat_json(self, system: str, messages: list[dict], feature: str) -> tuple[dict, Reply]:
        reply = self.chat(system, messages, feature, as_json=True)
        match = re.search(r"\{.*\}", reply.text, re.S)
        try:
            data = json.loads(match[0]) if match else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise LlmError("LLM không trả JSON hợp lệ")
        return data, reply


llm = Llm()
