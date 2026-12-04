"""Số đo Prometheus. /metrics chỉ để mạng nội bộ đọc: Caddy chặn đường dẫn này từ ngoài (deploy/Caddyfile)."""
from __future__ import annotations

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP = Histogram("hriam_http_seconds", "Thời gian xử lý request", ["method", "route", "status"],
                 buckets=(.01, .05, .1, .25, .5, 1, 2, 5, 10, 30))
AGENT = Counter("hriam_agent_requests_total", "Lượt hỏi trợ lý theo hướng xử lý", ["route", "router"])
GUARDRAIL = Counter("hriam_agent_guardrail_blocks_total", "Câu trả lời bị chặn vì có từ Ê Đê không rõ nguồn")
FEEDBACK = Counter("hriam_agent_feedback_total", "Đánh giá câu trả lời của trợ lý", ["score"])
LLM_TOKENS = Counter("hriam_llm_tokens_total", "Token LLM đã dùng", ["feature", "kind"])
REVIEWS = Counter("hriam_reviews_total", "Lượt duyệt của người bản ngữ", ["target", "decision"])
SPEECH = Histogram("hriam_speech_seconds", "Thời gian đọc hoặc nghe", ["task", "source"],
                   buckets=(.05, .1, .25, .5, 1, 2, 5, 10, 30, 60))


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def measure(request: Request, call_next):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")  # mẫu đường dẫn, không phải URL thật: tránh nổ số nhãn
            HTTP.labels(request.method, getattr(route, "path", "other"), str(status)).observe(time.perf_counter() - start)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
