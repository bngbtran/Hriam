"""Truy vết một lượt hỏi: các bước (span) và lượt gọi LLM (generation).

Luôn trả về để lưu vào bảng agent_turns. Có LANGFUSE_HOST và hai khoá thì gửi thêm tới Langfuse tự host qua API
ingestion, ở luồng phụ: Langfuse chậm hay tắt không ảnh hưởng người dùng.
"""
from __future__ import annotations

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx

from .config import settings

log = logging.getLogger("hriam.tracing")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="langfuse")


def enabled() -> bool:
    return bool(settings.langfuse_host and settings.langfuse_public_key and settings.langfuse_secret_key)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _post(events: list[dict]) -> None:
    try:
        httpx.post(f"{settings.langfuse_host.rstrip('/')}/api/public/ingestion", json={"batch": events}, timeout=10,
                   auth=(settings.langfuse_public_key, settings.langfuse_secret_key)).raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("Không gửi được trace tới Langfuse: %s", type(exc).__name__)


def _send(*events: tuple[str, dict]) -> None:
    if enabled():
        _pool.submit(_post, [{"id": str(uuid.uuid4()), "timestamp": _now(), "type": t, "body": b} for t, b in events])


class Trace:
    def __init__(self, name: str, user_id: str | None = None, session_id: str | None = None):
        self.id, self.name, self.user_id, self.session_id = str(uuid.uuid4()), name, user_id, session_id
        self.spans: list[dict] = []
        self._start = time.perf_counter()
        self._started_at = _now()

    @contextmanager
    def span(self, name: str, **data):
        """with trace.span("router") as s: ...; s["output"] = ...; gọi LLM thì đặt s["reply"] = Reply."""
        item: dict = {"name": name, **data, "started_at": _now()}
        start = time.perf_counter()
        try:
            yield item
        except Exception as exc:
            item["error"] = type(exc).__name__
            raise
        finally:
            item["ms"] = round((time.perf_counter() - start) * 1000)
            item["ended_at"] = _now()
            if reply := item.pop("reply", None):
                item |= {"model": reply.model, "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens}
            self.spans.append(item)

    @property
    def ms(self) -> int:
        return round((time.perf_counter() - self._start) * 1000)

    def finish(self, question: str, answer: str, tags: list[str], **metadata) -> None:
        events = [("trace-create", {"id": self.id, "name": self.name, "timestamp": self._started_at, "userId": self.user_id,
                                    "sessionId": self.session_id, "input": question, "output": answer, "tags": tags,
                                    "metadata": metadata})]
        for s in self.spans:
            body = {"id": str(uuid.uuid4()), "traceId": self.id, "name": s["name"], "startTime": s["started_at"],
                    "endTime": s["ended_at"], "input": s.get("input"), "output": s.get("output")}
            if s.get("error"):
                body |= {"level": "ERROR", "statusMessage": s["error"]}
            if s.get("model"):
                body |= {"model": s["model"], "usage": {"input": s["input_tokens"], "output": s["output_tokens"],
                                                        "unit": "TOKENS"}}
            events.append(("generation-create" if s.get("model") else "span-create", body))
        _send(*events)


def score(trace_id: str, value: float, comment: str | None = None) -> None:
    _send(("score-create", {"id": str(uuid.uuid4()), "traceId": trace_id, "name": "user_feedback", "value": value,
                            "comment": comment}))
