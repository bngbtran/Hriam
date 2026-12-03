# 11 — Coding Agent Brief (copy-ready)

Bạn là senior full-stack/ML engineer chịu trách nhiệm xây dựng **Ê Đê Video Dataset Builder** theo bộ tài liệu trong thư mục `docs/`.

## Mục tiêu

Xây một ứng dụng local-first xử lý các video người dùng tự đặt trong `Input/`, trích xuất slide/text/audio, tạo audio candidates, cung cấp waveform review UI và xuất dataset có original + cleaned audio.

## Bắt buộc đọc

Đọc toàn bộ:
- `README.md`
- `docs/01_PRODUCT_REQUIREMENTS.md`
- `docs/02_SYSTEM_REQUIREMENTS.md`
- `docs/03_ARCHITECTURE.md`
- `docs/04_MEDIA_AI_PIPELINE.md`
- `docs/05_DATA_MODEL_AND_API.md`
- `docs/06_REVIEW_STUDIO_UI.md`
- `docs/07_TEST_AND_BENCHMARK.md`
- `docs/08_IMPLEMENTATION_PLAN.md`
- `docs/09_INSTALLATION_AND_OPERATIONS.md`
- `docs/10_DECISIONS_AND_LIMITATIONS.md`

## Kiến trúc bắt buộc

- Backend Python + FastAPI.
- Frontend React + TypeScript.
- SQLite metadata; media ở filesystem.
- FFmpeg/ffprobe cho media.
- OCR qua adapter; PaddleOCR là baseline để benchmark.
- Silero VAD là speech region proposal, không phải word aligner.
- Waveform editor dùng wavesurfer.js Regions/Timeline hoặc giải pháp tương đương có drag/resize/loop.
- App chạy local, bind localhost, không cloud API, không telemetry.

## Ràng buộc không được vi phạm

1. Không tự download video. Chỉ scan `Input/`.
2. Không upload media hoặc transcript ra Internet.
3. Không ghi đè video/audio nguồn.
4. Không tự sửa chính tả Ê Đê hoặc dịch khi chưa có nguồn xác minh.
5. Luôn lưu raw OCR và corrected text riêng.
6. Không gọi speech region là word timestamp.
7. Không chia đều thời lượng câu thành timestamps cho từng từ.
8. Không auto-approve text/audio pairing.
9. Luôn giữ original audio độc lập với cleaned.
10. Synthetic TTS nếu có về sau phải tách riêng, không nằm trong MVP.
11. Mọi candidate phải giữ provenance và confidence/evidence.
12. Paths phải được validate; không cho arbitrary file access.

## Cách làm việc

- Trước tiên khảo sát repo hiện tại; không ghi đè code có sẵn.
- Lập implementation plan có thứ tự và chỉ ra file sẽ tạo/sửa.
- Triển khai theo phase trong `08_IMPLEMENTATION_PLAN.md`.
- Mỗi phase có tests và demo path cụ thể.
- Ưu tiên vertical slice hoạt động được thay vì scaffold dàn trải.
- Nếu library/version conflict, kiểm tra docs chính thức và pin version tương thích; cập nhật tài liệu.
- Nếu tính năng không thể kiểm chứng với dữ liệu Ê Đê, ghi rõ limitation và tạo review fallback.

## Definition of Done cho MVP

Người dùng có thể:
1. Đặt video trong `Input/`.
2. Scan và xem metadata video.
3. Analyze và xem slide/frame candidates.
4. OCR và export text candidates XLSX/CSV.
5. Mở video audio waveform.
6. Dùng chuột kéo start/end để tạo hoặc chỉnh audio segment.
7. Liên kết segment với text Ê Đê và nghĩa Việt.
8. Nghe original và cleaned.
9. Approve/reject/mark needs review.
10. Export approved dataset với manifest và checksums.

## Báo cáo sau mỗi phase

Trả về:
- Tóm tắt thay đổi.
- Danh sách file tạo/sửa.
- Test đã chạy và kết quả thật.
- Lệnh chạy ứng dụng.
- Cách kiểm thử thủ công.
- Known limitations và phần chưa triển khai.

Không tuyên bố hoàn tất nếu tests chưa chạy hoặc chức năng chưa được kiểm chứng.
