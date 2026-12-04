#!/bin/sh
# Chạy lại phiên bản cũ: sh deploy/rollback.sh <git sha>
# Chỉ đổi mã, không lùi cấu trúc database. Migration mới phải tương thích với bản mã liền trước.
set -eu
[ -n "${1:-}" ] || { echo "Cách dùng: sh deploy/rollback.sh <git sha>"; exit 1; }
IMAGE="ghcr.io/bngbtran/hriam:$1"
docker pull "$IMAGE"
sed -i "s#^APP_IMAGE=.*#APP_IMAGE=$IMAGE#" deploy/.env
docker compose -f deploy/docker-compose.yml up -d --no-build app
