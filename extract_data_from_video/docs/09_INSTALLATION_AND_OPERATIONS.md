# 09 — Installation, Configuration & Operations

## 1. Target environment

MVP ưu tiên Ubuntu Linux. Nên khóa phiên bản Python/Node dependencies trong lock files. Hỗ trợ CPU-only bắt buộc; GPU là tùy chọn. Không giả định có sẵn NVIDIA/CUDA.

## 2. System dependencies

- FFmpeg và ffprobe.
- Python runtime tương thích với OCR/VAD packages.
- Node.js LTS tương thích với Vite/React.
- Git.

Kiểm tra:

```bash
ffmpeg -version
ffprobe -version
python3 --version
node --version
npm --version
```

## 3. Project bootstrap (mẫu)

```bash
mkdir -p ede-video-dataset-builder/{Input,Workspace,Review,Dataset,data,models,logs,config}
cd ede-video-dataset-builder
```

Backend:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
# Cài từ pyproject/requirements lock của repository sau khi coding agent tạo
pip install -e .
```

Frontend:

```bash
cd ../frontend
npm ci
```

Chạy dev (lệnh cuối cùng phải khớp package scripts thực tế):

```bash
# Terminal 1
cd backend && source .venv/bin/activate && uvicorn app.main:app --host 127.0.0.1 --port 8765 --reload

# Terminal 2
cd frontend && npm run dev -- --host 127.0.0.1
```

Không coi những lệnh `pip install -e .`/`npm ci` là sẵn dùng trước khi repository scaffold và lock file được tạo.

## 4. Offline model setup

Model weights được cài trước một cách có chủ động. App cần có lệnh `models doctor` hoặc trang Model Status hiển thị:
- Model đã cài/chưa cài.
- Đường dẫn local.
- Version/checksum.
- License/source URL.
- Engine có thể chạy CPU/GPU không.

Sau khi setup, runtime pipeline phải hoạt động khi ngắt Internet. Không tự tải model trong lúc xử lý video.

## 5. Config mẫu

Xem `examples/config.example.yaml`. Nguyên tắc:
- Tất cả threshold có thể thay đổi qua config.
- Mỗi job snapshot config để tái lập.
- Không hardcode timestamp/pause thresholds.
- Có preset `safe_default` ưu tiên không cắt quá ngắn.

## 6. Disk management

- Workspace intermediate có thể lớn; hiển thị dung lượng ước tính nếu có thể.
- Không tự xóa Dataset.
- Có lệnh Cleanup Workspace chỉ xóa artifact tái tạo được và yêu cầu xác nhận.
- Luôn giữ manifest và DB khi cleanup.
- Có checksum cho audio đã duyệt.

## 7. Backup/restore

Backup tối thiểu:
- SQLite DB.
- `Dataset/`.
- Project config.
- Export manifests/checksums.

Video nguồn có thể được backup riêng; manifest giữ filename/path/hash để truy vết. Restore phải kiểm tra hash nếu nguồn được di chuyển.

## 8. Troubleshooting

### FFmpeg not found
Kiểm tra PATH và cài FFmpeg từ package manager phù hợp hệ điều hành.

### Video scan sees no audio
Kiểm tra `ffprobe` output và chọn đúng audio stream nếu file có nhiều track.

### OCR output missing Ê Đê marks
Giữ frame; thử preset resize/contrast hoặc engine khác; người dùng sửa thủ công. Không tự xóa/đoán dấu.

### VAD misses low-volume words
Nghe waveform, thay đổi VAD threshold/padding hoặc tạo segment thủ công; không coi VAD là transcript.

### Cleaned audio sounds metallic
Tắt denoise hoặc giảm strength; export original vẫn độc lập.

### Waveform slow on long video
Dùng peaks cache/chunked waveform, lazy load audio ranges và giới hạn số candidate render cùng lúc.

## 9. Runtime privacy check

Trong MVP, có thể test offline bằng cách ngắt mạng sau khi model/dependencies cài xong. Scan/process/export không được phụ thuộc network. Có thể dùng firewall/strace hoặc network monitor để kiểm chứng app không mở kết nối ngoài dự kiến.
