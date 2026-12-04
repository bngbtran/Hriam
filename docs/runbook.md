# Sổ tay vận hành

> Các file trong `deploy/` đã được kiểm tra cú pháp nhưng **chưa chạy thử trên VPS**. Lần deploy đầu nên có người theo dõi.

## Deploy lần đầu

1. Trỏ `DOMAIN`, `langfuse.DOMAIN`, `grafana.DOMAIN` về IP của VPS.
2. Trên VPS:
   ```bash
   git clone https://github.com/bngbtran/Hriam.git /opt/hriam && cd /opt/hriam
   cp deploy/.env.example deploy/.env    # điền đủ các khoá
   git lfs install && git lfs pull       # tải mô hình dịch trong models/
   mkdir -p data/speech                  # chép data/speech/tts từ máy train
   docker compose -f deploy/docker-compose.yml up -d --build
   docker compose -f deploy/docker-compose.yml exec app python -m app.cli create-admin --username admin
   docker compose -f deploy/docker-compose.yml exec app python -m app.cli import-clips
   ```
3. Langfuse: mở `https://langfuse.DOMAIN`, tạo tài khoản và dự án, tạo khoá API. Điền `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_DISABLE_SIGNUP=true` vào `deploy/.env` rồi chạy lại `up -d`.
4. Gán vai trò cho người duyệt: Quản trị → Người dùng → `language_expert`.

## Deploy tự động

Đặt biến `DEPLOY_ENABLED=true` và các secret `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS` trong GitHub. Mỗi lần `main` qua CI, image được build, đẩy lên GHCR và cập nhật VPS. VPS cần đăng nhập GHCR một lần nếu image để private.

## Sự cố

| Dấu hiệu | Xử lý |
|---|---|
| Bản mới lỗi | `sh deploy/rollback.sh <git sha cũ>` |
| `AppDown` | `docker compose -f deploy/docker-compose.yml logs --tail 100 app`; hết RAM thì tắt `TTS_PRELOAD` hoặc đặt `ASR_ENABLED=false` |
| `HighErrorRate` | Tìm `request_id` trong log theo mã người dùng gửi |
| `SlowSpeech` | Nhiều người nói cùng lúc; mỗi lúc chỉ xử lý một lượt |
| `GuardrailSpike` | Xem các trace `general` trong Langfuse; LLM có thể vừa đổi phiên bản |
| Trợ lý chỉ trả lời theo mẫu | LLM lỗi hoặc hết hạn mức; app tự chuyển sang luật, kiểm tra key |

## Sao lưu

`deploy/backup.sh` chạy hằng ngày bằng cron (lệnh ở đầu file). Đặt `BACKUP_REMOTE` để chép ra ngoài VPS. Khôi phục bằng `sh deploy/restore.sh FILE.dump`; script tự sao lưu bản hiện tại trước. Thử khôi phục một lần trước khi có dữ liệu duyệt thật.

## Cập nhật giọng đọc

1. `python -m app.cli export-clips`, rồi `python scripts/tts_train.py prepare`.
2. Chạy `notebooks/train_tts_kaggle.ipynb` trên Kaggle.
3. Qua quality gate thì cho người bản ngữ nghe thử, rồi chép vào `models/tts-ede/` và khởi động lại `app`. Lùi lại: xoá thư mục đó.

## Trích dữ liệu từ file

- Cần `pip install -r requirements.txt` và `alembic upgrade head`. Thiếu thư viện thì trang báo chưa dùng được.
- File nằm ở `STORAGE_DIR/imports/<id>/`. Lỗi khi xử lý: xem `worker.log` trong đó, sửa rồi bấm "Chạy tiếp" (giữ các bước đã xong).
- Máy chủ tắt giữa chừng thì lần khởi động sau tự chạy tiếp.
- Giới hạn dung lượng: `MAX_IMPORT_MB`, mặc định 1024.
