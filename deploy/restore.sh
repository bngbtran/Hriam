#!/bin/sh
# Khôi phục: sh deploy/restore.sh /var/backups/hriam/hriam-....dump
# GHI ĐÈ database hiện tại, nên sao lưu bản hiện tại trước.
set -eu
[ -f "${1:-}" ] || { echo "Cách dùng: sh deploy/restore.sh FILE.dump"; exit 1; }
sh "$(dirname "$0")/backup.sh"
docker compose -f deploy/docker-compose.yml stop app
docker compose -f deploy/docker-compose.yml exec -T postgres pg_restore -U hriam -d hriam --clean --if-exists --single-transaction < "$1"
docker compose -f deploy/docker-compose.yml start app
