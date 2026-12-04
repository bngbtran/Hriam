# Ê Đê Video Dataset Builder

Bộ tài liệu đặc tả để xây dựng ứng dụng/bot local xử lý video bài giảng Ê Đê do người dùng tự cung cấp trong thư mục `Input`, trích xuất văn bản Ê Đê–tiếng Việt và tạo audio phát âm có kiểm duyệt.

> **Mục tiêu MVP:** tạo được ứng viên văn bản/audio có nguồn gốc rõ ràng; cho phép sửa OCR và kéo ranh giới audio trên waveform; xuất dataset có audio gốc và audio làm sạch. Không đặt mục tiêu tự động căn chỉnh từng từ Ê Đê 100% ngay từ đầu.

## Đọc tài liệu theo thứ tự

1. `docs/01_PRODUCT_REQUIREMENTS.md` — PRD, phạm vi và người dùng.
2. `docs/02_SYSTEM_REQUIREMENTS.md` — yêu cầu chức năng/phi chức năng và nghiệm thu.
3. `docs/03_ARCHITECTURE.md` — kiến trúc, stack và luồng dữ liệu.
4. `docs/04_MEDIA_AI_PIPELINE.md` — video, slide, OCR, audio, VAD và alignment.
5. `docs/05_DATA_MODEL_AND_API.md` — schema, API và format export.
6. `docs/06_REVIEW_STUDIO_UI.md` — waveform review UX.
7. `docs/07_TEST_AND_BENCHMARK.md` — kiểm thử và benchmark.
8. `docs/08_IMPLEMENTATION_PLAN.md` — roadmap và task cho coding agent.
9. `docs/09_INSTALLATION_AND_OPERATIONS.md` — setup và vận hành.
10. `docs/10_DECISIONS_AND_LIMITATIONS.md` — quyết định và rủi ro.
11. `docs/11_CODING_AGENT_BRIEF.md` — brief giao trực tiếp cho AI coding agent.
12. `docs/12_TECH_REFERENCES.md` — tài liệu tham khảo kỹ thuật và lưu ý license/model.
13. `examples/config.example.yaml` — cấu hình mẫu.
14. `examples/dataset_manifest.example.json` — record dataset mẫu.

## Quy ước vận hành

- Người dùng tự tải video và đặt vào `Input/`. Ứng dụng **không tự tìm kiếm, tải video, upload video hoặc gọi cloud API**.
- Runtime mặc định xử lý local, không gửi dữ liệu ra ngoài. Model weights được cài riêng trước khi xử lý.
- Không ghi đè file video/audio nguồn.
- Không tự sửa chính tả Ê Đê bằng suy đoán. Giữ OCR thô và bản sửa của người dùng riêng biệt.
- Không coi VAD là word aligner. VAD chỉ xác định vùng có tiếng nói.
- Không tự ghép từ với audio khi thiếu bằng chứng. Candidate chưa chắc phải được đưa vào hàng chờ duyệt.
- `original`, `cleaned`, `synthetic` là các loại artifact riêng biệt.

## Cấu trúc runtime dự kiến

```text
ProjectRoot/
├── Input/                  # Video do người dùng tự đặt
├── Workspace/              # Trung gian, có thể tái tạo
│   ├── audio_full/
│   ├── frames/
│   ├── thumbnails/
│   └── temp/
├── Review/                 # Candidate chờ duyệt
│   ├── audio/
│   └── exports/
├── Dataset/                # Artifact đã duyệt
│   ├── original/
│   ├── cleaned/
│   ├── synthetic/           # Chỉ dùng nếu có TTS về sau
│   └── exports/
├── models/                  # Model local, không commit Git
├── data/                    # SQLite và cache
├── logs/
└── config/
```

## Trạng thái tài liệu

Đây là đặc tả đề xuất cho MVP. Ngưỡng confidence, pause threshold, preset enhancement và model OCR/ASR phải được hiệu chỉnh trên video thực tế trước khi coi là cấu hình production.
