#!/bin/sh
# Sao lưu Postgres (kết quả duyệt của người bản ngữ không làm lại được). Cron hằng ngày:
#   0 2 * * * cd /opt/hriam && sh deploy/backup.sh >> /var/log/hriam-backup.log 2>&1
# BACKUP_REMOTE (tuỳ chọn): đích rclone ngoài VPS, ví dụ gdrive:hriam-backup
set -eu
DIR=${BACKUP_DIR:-/var/backups/hriam}
FILE="$DIR/hriam-$(date +%Y%m%d-%H%M%S).dump"
mkdir -p "$DIR"
docker compose -f deploy/docker-compose.yml exec -T postgres pg_dump -U hriam -Fc hriam > "$FILE.part"
# đọc lại mục lục để chắc file dùng được, rồi mới đổi tên
docker compose -f deploy/docker-compose.yml exec -T postgres pg_restore -l < "$FILE.part" > /dev/null
mv "$FILE.part" "$FILE"
[ -z "${BACKUP_REMOTE:-}" ] || rclone copy "$FILE" "$BACKUP_REMOTE"
find "$DIR" -name 'hriam-*.dump' -mtime +14 -delete
echo "Đã sao lưu: $FILE"
