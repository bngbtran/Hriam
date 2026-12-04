# Một image phục vụ cả API và giao diện. Build từ gốc repo: docker build -f deploy/Dockerfile .
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend .
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/data/hf-cache
RUN apt-get update && apt-get install -y --no-install-recommends curl libsndfile1 && rm -rf /var/lib/apt/lists/* \
 && useradd -m -u 1000 app && mkdir -p /data && chown app /data
WORKDIR /app
COPY requirements.txt ./
RUN pip install torch==2.12.0 --index-url https://download.pytorch.org/whl/cpu \
 && sed '/^## 3/,$d' requirements.txt > /tmp/requirements.txt && pip install -r /tmp/requirements.txt
COPY backend backend
COPY config config
COPY scripts/translate.py scripts/ede_tts.py scripts/ede_ctc.py scripts/
COPY data/dictionary/dictionary_full.json data/dictionary/
COPY data/culture data/culture
COPY data/lexicon data/lexicon
COPY --from=web /web/dist frontend/dist
USER app
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD curl -fsS http://127.0.0.1:8000/api/v1/health || exit 1
# setup chạy lại nhiều lần vẫn an toàn: cập nhật bảng, vai trò, nhập từ điển nếu thiếu
CMD ["sh", "-c", "python -m app.cli setup && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
