"""Gọi LLM qua API tương thích OpenAI (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL).

Không đặt LLM_API_KEY mà có GEMINI_API_KEY thì dùng cổng tương thích OpenAI của Gemini. Không có key nào thì
available() = False và nơi gọi phải tự chạy theo luật; LLM là phần cải thiện, không phải điều kiện để app hoạt động.
Nội dung gửi đi rời khỏi máy chủ: che số điện thoại và email trước.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import httpx

from ..core.config import settings
from ..core.metrics import LLM_TOKENS

GEMINI_OPENAI = "https://generativelanguage.googleapis.com/v1beta/openai"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"(?<!\d)(?:\+?84|0)[\d .-]{8,13}\d(?!\d)")


BUSY = (429, 500, 502, 503, 504)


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
    @staticmethod
    def _endpoint() -> tuple[str, str, str]:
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
        try:
            for name in dict.fromkeys(m for m in (model, settings.llm_fallback_model) if m):
                model = body["model"] = name
                r = httpx.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"},
                               timeout=settings.llm_timeout_s)
                if r.status_code not in BUSY:
                    break
            r.raise_for_status()
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LlmError(type(exc).__name__) from exc  # không đưa nội dung lỗi ra ngoài: có thể chứa key
        usage = data.get("usage") or {}
        reply = Reply(text.strip(), model, usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0)
        LLM_TOKENS.labels(feature, "input").inc(reply.input_tokens)
        LLM_TOKENS.labels(feature, "output").inc(reply.output_tokens)
        return reply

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
