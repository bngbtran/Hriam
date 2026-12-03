# 10 — Architecture Decisions, Assumptions & Limitations

## 1. Architecture Decision Records

### ADR-001 — Local-first modular monolith

**Decision:** Python backend + React frontend + SQLite, chạy local.  
**Reason:** dễ phát triển, ít vận hành, không cần cloud/queue service trong MVP.  
**Trade-off:** không tối ưu cho xử lý song song nhiều máy; có thể tách worker khi thực sự cần.

### ADR-002 — User-managed input videos

**Decision:** app chỉ đọc folder `Input/`; không tự tải video.  
**Reason:** giảm chi phí, chủ động nguồn dữ liệu, tránh phụ thuộc nền tảng bên ngoài.  
**Trade-off:** người dùng tự quản lý tải video và quyền sử dụng.

### ADR-003 — OCR output is reviewable, not authoritative

**Decision:** giữ OCR raw, confidence, bbox; corrected text riêng.  
**Reason:** chữ Ê Đê có thể không nằm trong phạm vi ngôn ngữ/font được model OCR kiểm thử.  
**Trade-off:** cần công sức người duyệt ở giai đoạn đầu.

### ADR-004 — VAD is not forced alignment

**Decision:** dùng VAD để tạo speech regions; không tự coi đó là word timestamps.  
**Reason:** phát hiện có giọng nói không đồng nghĩa nhận diện ranh giới từ hoặc biết từ nào đang được đọc.  
**Trade-off:** đọc liên tục cần thao tác duyệt thủ công hoặc mô hình căn chỉnh đã benchmark.

### ADR-005 — Original and cleaned are separate assets

**Decision:** original không xử lý; cleaned là derivative.  
**Reason:** giữ tính xác thực, so sánh chất lượng và tái xử lý được.

### ADR-006 — No TTS in MVP

**Decision:** không tạo phát âm tổng hợp trong MVP.  
**Reason:** TTS có thể tạo phát âm sai hoặc không đúng dialect, và không thay thế được giọng nói người dạy.  
**Future:** nếu thêm, bắt buộc gắn synthetic label và người bản ngữ kiểm tra.

## 2. Assumptions cần xác minh

- Slide chủ yếu dùng chữ Latin.
- Bản dịch tiếng Việt thường nằm gần text Ê Đê về mặt bố cục.
- Video có thể chứa một hoặc nhiều audio track.
- Người dùng có thể tự kiểm tra/sửa text Ê Đê và nghe audio.
- Tên file, dialect hoặc nguồn video không đủ để tự kết luận dialect.
- User muốn lưu cả phrase/sentence audio và word audio khi có thể; phrase-level được chấp nhận khi không có bằng chứng word-level.

## 3. Các giới hạn kỹ thuật cần minh bạch

### OCR
OCR hỗ trợ Vietnamese/Latin không đồng nghĩa hỗ trợ chuẩn chính tả Ê Đê đầy đủ. Font, dấu, ký tự hiếm, chất lượng video và layout làm kết quả thay đổi. Cần benchmark riêng.

### ASR
Không được mặc định Whisper nhận dạng Ê Đê tốt. Có thể thử transcript từ ngôn ngữ gần hoặc model fine-tuned trong tương lai, nhưng mọi transcript phải được đánh dấu nguồn và confidence. Không dùng bản transcript phỏng đoán để force align.

### Forced alignment
Forced alignment cần transcript tương đối đúng và acoustic/phoneme model phù hợp ngôn ngữ. Nếu không có model được kiểm chứng cho Ê Đê/dialect đó, word-level timestamp không đáng tin. MVP lưu phrase/sentence segment trước.

### Denoise
Noise reduction có thể xóa phụ âm nhỏ hoặc làm biến dạng đặc trưng phát âm. Vì vậy original phải được giữ; cleaned chỉ là bản tùy chọn để nghe/khai thác.

### Slide-text-audio pairing
Một slide có thể hiển thị nhiều mục nhưng giáo viên nói xen giải thích, bỏ mục, đọc lại hoặc đổi thứ tự. Pairing dựa trên vị trí/thứ tự chỉ là hypothesis.

## 4. Confidence policy

Không gộp tất cả confidence thành một con số không giải thích được. Lưu riêng:
- OCR confidence.
- Layout classification confidence.
- Language-role/pairing confidence.
- VAD confidence.
- Alignment confidence.
- Human review state.

Không dùng confidence model thô làm xác suất đúng nếu chưa calibration.

## 5. Rủi ro và biện pháp

| Rủi ro | Hậu quả | Biện pháp |
|---|---|---|
| OCR sai ký tự Ê Đê | Sai transcript | Raw/corrected tách biệt, benchmark, review |
| Ghép nhầm bản dịch | Dataset sai ngữ nghĩa | Evidence geometry, unknown state, human approval |
| VAD bỏ sót âm nhỏ | Audio bị cắt mất từ | Padding, manual waveform edit, test noise/low-volume |
| Forced alignment không hỗ trợ Ê Đê | Timestamp sai | Tắt mặc định, model gate, phrase-level fallback |
| Denoise làm mất âm | Mẫu phát âm sai | Giữ original và A/B review |
| Duplicate frame | OCR/export trùng | pHash + OCR similarity + user merge |
| App crash khi xử lý | DB/artifact không đồng bộ | persisted steps, temp files, atomic rename |
| Model tự tải/gửi dữ liệu | Vi phạm local-only | Không network runtime, offline test |

## 6. Những quyết định cần người dùng xác nhận trong quá trình build

Không cần chặn việc khởi tạo MVP, nhưng trước khi đóng gói bản ổn định nên chốt:
- Ngôn ngữ/biến thể Ê Đê và quy ước chính tả sẽ dùng trong dataset.
- Format audio final (WAV PCM, sample rate, mono/stereo).
- Quy tắc đặt speaker ID và consent/usage rights cho giọng người trong video.
- Có cần giữ video source kèm dataset export hay chỉ giữ video path/hash.
- Cleaned audio preset mặc định sau khi nghe benchmark.
