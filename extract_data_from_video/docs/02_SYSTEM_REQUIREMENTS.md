# 02 — System Requirements Specification (SRS)

## 1. Quy ước ưu tiên

- **P0:** bắt buộc để MVP hoạt động.
- **P1:** quan trọng, có thể triển khai sau lõi MVP.
- **P2:** mở rộng.

## 2. Functional requirements

### FR-001 — Input scanner (P0)
- Quét file video trong `Input/` theo extension cấu hình.
- Dùng `ffprobe` đọc duration, resolution, codec, frame rate và audio stream count.
- Sinh stable `video_id` từ content hash, không chỉ từ filename.
- Phát hiện trùng nội dung, tránh chạy lại khi artifact còn hợp lệ.
- File không có audio vẫn chạy video/OCR và có warning.
- Không sửa, di chuyển hoặc xóa file nguồn.

### FR-002 — Job manager và resume (P0)
- Mỗi lần xử lý có `job_id` và step state.
- Job state: `queued`, `running`, `succeeded`, `partial`, `failed`, `cancelled`.
- Mỗi step lưu thời gian, lỗi, config hash, model version và output path.
- Khi app đóng bất thường, lần chạy sau resume từ step cuối có output hợp lệ.
- Cancel phải dừng an toàn; file tạm không được coi là output hoàn tất.

### FR-003 — Slide/frame analysis (P0)
- Phát hiện scene cut và thay đổi nội dung slide.
- Lấy frame đại diện; so sánh ảnh/OCR để tránh duplicate.
- Lưu timestamp và thumbnail.
- Hỗ trợ slide giữ lâu, fade transition, video người dạy, slide animation.
- Không giả định mọi scene cut đều là slide mới.

### FR-004 — OCR và layout analysis (P0)
- OCR trả về text, bounding box, confidence cho từng block.
- Lưu frame gốc và frame derivative đã tiền xử lý nếu có.
- Ghép text box thành dòng theo hình học.
- Phân tích bố cục: hai cột, cặp dòng, một cột, subtitle, unknown.
- Đề xuất `ede_text`/`vietnamese_text`, nhưng không tự khẳng định khi layout mơ hồ.
- Giữ OCR thô; bản người dùng sửa là field riêng.
- Gắn review flag nếu confidence thấp, text chồng lấn hoặc không ghép được.

### FR-005 — Slide classification (P0)
Class tối thiểu:
- `SINGLE_BILINGUAL_ITEM`
- `MULTI_ROW_BILINGUAL`
- `BILINGUAL_SENTENCE_OR_PARAGRAPH`
- `SUBTITLE_OR_CAPTION`
- `TEXT_ONLY_UNCLEAR_LANGUAGE`
- `NO_RELEVANT_TEXT`
- `UNKNOWN_LAYOUT`

Mỗi class có confidence, evidence và khả năng user override.

### FR-006 — Text candidate export (P0)
- Xuất XLSX và CSV sau OCR.
- Mỗi dòng là một phrase/item candidate. Slide có 5 cặp thì tạo 5 dòng nếu layout tách được.
- Dòng chưa ghép được vẫn export với `review_status=NEEDS_REVIEW`; không tự sinh translation.
- Export raw/proposed/corrected text, slide timestamp, OCR confidence và bbox reference.

### FR-007 — Audio extraction (P0)
- Extract audio track thành PCM WAV làm việc; lưu codec nguồn và transform settings.
- Không enhancement vào bản original.
- Lưu audio stream index và offset đồng bộ timeline video.
- Nhiều audio track: cho user chọn hoặc chọn track đầu tiên decode được, kèm warning.

### FR-008 — Speech activity và pause detection (P0)
- VAD đề xuất vùng có tiếng nói.
- Tính energy/silence profile hỗ trợ fine trim.
- Configurable: threshold, min speech duration, min silence gap, padding.
- VAD output là speech region, không phải word timestamp.
- Cho phép gộp speech region ngắn gần nhau.

### FR-009 — Reading-style classification (P0)
- `WORD_BY_WORD`: giáo viên đọc từng mục riêng.
- `ITEMS_ON_SLIDE`: nhiều mục trên slide, đọc tuần tự.
- `CONTINUOUS_SENTENCE`: đọc liên tục câu/đoạn.
- `MIXED`: thay đổi kiểu trong video.

Phân loại theo time window/slide dựa vào slide class, số item, pause và thứ tự nội dung. Cho user override. Confidence thấp thì dùng `UNKNOWN`.

### FR-010 — Audio candidate alignment (P0)
- Sinh candidate từ VAD, pause, slide timeline và thứ tự đọc.
- Slide nhiều dòng: candidate theo speech turn nếu pause cho phép; không ép one-to-one.
- Đọc liên tục: candidate cấp câu/đoạn trước. Chỉ tạo word-level candidate khi transcript được xác nhận và alignment model đã benchmark cho tiếng/biến thể tương ứng.
- Candidate có thể liên kết 0..n text item và 0..n speech region trước khi duyệt.
- UI cho phép user ghép/sửa thủ công.

### FR-011 — Original audio segment (P0)
- Khi approve, crop từ unprocessed source track.
- Crop theo timestamp/sample index đã duyệt.
- Ghi metadata nguồn và timestamp.
- Không denoise, EQ hoặc normalize vào original.

### FR-012 — Cleaned audio segment (P0)
- Tạo cleaned variant từ cùng source crop.
- MVP hỗ trợ optional high-pass/low-cut, denoise, loudness normalization/peak limiting.
- Lưu pipeline version, model version, parameters và output format.
- Cho user nghe A/B trước khi approve.
- Có thể bỏ cleaned nếu kết quả làm méo giọng.

### FR-013 — Review Studio (P0)
- Waveform + timeline.
- Kéo start/end marker; zoom, pan, loop selected region, play/pause, playback speed.
- Split, merge, reset to suggestion.
- Hiển thị video frame/slide tương ứng với playhead.
- Hiển thị và sửa text Ê Đê/tiếng Việt.
- Link audio với phrase, nhiều từ hoặc cả câu.
- Accept, Reject, Needs review, Skip.
- Hiển thị original/cleaned và trạng thái generate.

### FR-014 — Dataset export (P0)
- Export `approved` chỉ gồm record accept.
- Export audio files + manifest CSV/JSONL/XLSX.
- Record có ID bất biến, transcript, translation nếu có, timestamps, provenance, review status, audio type, paths và processing metadata.
- Candidates chưa duyệt chỉ export trong gói riêng, gắn trạng thái rõ.
- Deterministic filenames; không ghi đè record khác.

### FR-015 — Local-only (P0)
- Runtime không gọi URL bên ngoài.
- Không telemetry mặc định.
- Model weights được cài chủ động trước; thiếu model thì báo lỗi rõ.
- API bind localhost; không mở LAN trừ khi user chủ động bật.

### FR-016 — Project/config management (P1)
- Tạo/mở project, chọn folder Input/Workspace/Review/Dataset.
- Preset OCR/VAD/enhancement.
- Export/import config và version config trong mỗi job.

### FR-017 — Speaker metadata (P1)
- Gắn speaker ID thủ công.
- Không dùng diarization tự động ở MVP nếu chưa benchmark.

### FR-018 — Synthetic pronunciation (P2)
- Nếu có TTS, gắn `audio_type=synthetic`, model/voice/version.
- Không thay thế original và không trộn vào corpus giọng người thật.
- Cần người bản ngữ kiểm tra phát âm.

## 3. Non-functional requirements

- **NFR-001 Reliability:** crash/restart không làm hỏng source hoặc hiểu nhầm artifact dở dang.
- **NFR-002 Traceability:** truy ngược được video, time range, slide/frame và job.
- **NFR-003 Performance:** xử lý batch, CPU-only được; GPU optional.
- **NFR-004 Storage:** media ở filesystem, SQLite chỉ metadata.
- **NFR-005 Privacy:** không network egress mặc định.
- **NFR-006 Usability:** cắt audio chính bằng chuột trên waveform, không bắt buộc nhập timestamp.
- **NFR-007 Portability:** ưu tiên Ubuntu Linux; thiết kế để đóng gói Windows sau MVP.
- **NFR-008 Reproducibility:** lưu app version, config hash, model/version và transform parameters.
- **NFR-009 Accessibility:** keyboard shortcuts, focus states, nhãn rõ, không chỉ dựa vào màu.
- **NFR-010 Integrity:** DB transaction, atomic file rename, checksum artifact.

## 4. Acceptance criteria

- AC-01: Scan Input không thay đổi file nguồn.
- AC-02: Scan cùng file nhiều lần không tạo video record duplicate.
- AC-03: Có thể resume job sau khi app bị đóng.
- AC-04: Slide nhiều dòng song ngữ xuất thành nhiều candidate hoặc được đánh dấu không tách được.
- AC-05: OCR giữ raw text và confidence.
- AC-06: VAD output mang loại `speech_region`, không phải word alignment.
- AC-07: Người dùng kéo waveform boundary mà không cần nhập timestamp.
- AC-08: Segment accepted tạo original và cleaned, hoặc lưu trạng thái vì sao cleaned chưa tạo được.
- AC-09: Export approved chỉ có record được duyệt.
- AC-10: App hoạt động offline sau khi cài dependency/model.
