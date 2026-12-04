# 07 — Test Plan & Benchmark Protocol

## 1. Mục tiêu

Đánh giá hệ thống trên dữ liệu video Ê Đê thực tế, không dựa vào điểm số demo từ ngôn ngữ khác. Mục tiêu là đo chính xác phần nào tự động được, phần nào cần user chỉnh, và ngưỡng nào có thể dùng để giảm thao tác thủ công.

## 2. Benchmark corpus ban đầu

Tạo một bộ benchmark nhỏ nhưng đại diện, có nhãn thủ công:

- Video nhiều kiểu: slide đơn, slide nhiều dòng song ngữ, câu/đoạn, phụ đề, teacher-only, video trộn.
- Có điều kiện âm thanh khác nhau: yên tĩnh, noise nền, nhạc nền, âm lượng nhỏ, vọng/phòng học.
- Có nhiều font/cỡ chữ/màu nền/độ phân giải.
- Có video có nhiều lần đọc và giải thích xen kẽ.

Khuyến nghị vòng thử nghiệm đầu: chọn khoảng 10–20 video tiêu biểu để làm corpus benchmark; mỗi kiểu đọc nên có đủ ví dụ để phát hiện lỗi. Đây là gợi ý lập kế hoạch, không phải yêu cầu dataset tối thiểu cố định.

### Ground truth cần tạo

- Danh sách slide instance: start/end.
- Representative frame cho từng slide.
- Text blocks đã chép thủ công.
- Cặp Ê Đê–Việt được xác minh bởi người hiểu ngôn ngữ.
- Reading style theo từng vùng.
- Speech region và segment boundary tham chiếu.
- Segment-level transcript đúng; word timestamp chỉ khi người gán nhãn thực sự có thể xác định.

## 3. Test suites

### A. Input/scanner
- Một video hợp lệ.
- Video cùng nội dung đổi tên.
- File byte-identical duplicate.
- Video không audio.
- Video nhiều audio track.
- Video corrupt/truncated.
- Input folder chứa file không phải video.

Expected: source không thay đổi; duplicate detection dựa hash; file lỗi không làm dừng batch.

### B. Scene/frame/slide
- Hard cut.
- Fade in/out.
- Slide giữ lâu.
- Cùng slide xuất hiện nhiều lần.
- Animation từng bullet.
- Zoom camera vào slide.
- Video người dạy cut giữa các slide.

Metrics:
- Slide boundary precision/recall/F1 với tolerance thời gian cấu hình.
- Duplicate rate: số slide instance trùng không cần thiết.
- Missed slide rate.

### C. OCR/layout
- Ê Đê text có dấu/ký tự đặc thù nếu xuất hiện.
- Tiếng Việt đủ dấu.
- Hai cột, hai dòng, 5+ row, text block nhiều dòng.
- Font nhỏ, low contrast, chữ nghiêng, motion blur.

Metrics:
- CER/WER riêng từng ngôn ngữ (không gộp Ê Đê với Việt).
- Text block detection precision/recall.
- Pairing accuracy: đúng cặp song ngữ / tổng cặp được đề xuất.
- Review rate: tỷ lệ cần con người sửa.
- Không đo OCR confidence như thể đó là xác suất đúng đã hiệu chuẩn; cần calibration nếu muốn diễn giải xác suất.

### D. VAD/pause
- Lời nói rõ.
- Từ ngắn, âm nhỏ.
- Ngập ngừng, pause nội bộ.
- Nhạc nền, tiếng quạt, tiếng lớp học.
- Giáo viên đọc và giải thích.

Metrics:
- Speech region precision/recall/F1.
- Boundary error: absolute start/end error so với ground truth.
- False split rate và missed speech rate.
- Tính riêng theo kiểu đọc và điều kiện noise.

### E. Alignment candidates
- WORD_BY_WORD.
- ITEMS_ON_SLIDE.
- CONTINUOUS_SENTENCE.
- MIXED.
- Lặp lại một từ/câu.
- Một speech turn đọc nhiều text item.

Metrics:
- Correct text-audio association rate.
- Candidate accept rate.
- Candidate adjust rate.
- Candidate reject rate.
- Tỷ lệ dangerous false match (ghép sai mà confidence cao) — chỉ số cần giảm tối đa.

### F. Audio asset
- Original crop sample-accurate.
- Cleaned không clipping.
- Audio segment không bị cắt phụ âm đầu/cuối.
- Hash/manifest đúng.
- Regenerate cleaned không thay original.

Metrics:
- Crop boundary error theo sample/time.
- Peak clipping count.
- Human listening rating cho clarity/naturalness/artifact.
- So sánh cleaned vs original trên cùng segment.

### G. UI/API
- Kéo start/end và autosave/apply.
- Split/merge/undo.
- Mở candidate tiếp theo.
- API path traversal bị từ chối.
- Cancel/resume job.
- Browser refresh không mất review đã lưu.

## 4. Quality gates gợi ý

Không cứng nhắc đặt threshold trước khi có corpus. Dùng gate theo từng bước:

- OCR: mọi block thấp confidence phải được đánh dấu review.
- Pairing: chưa có benchmark thì không auto-approve.
- VAD: dùng để đề xuất vùng lời nói, không dùng để kết luận word boundary.
- Alignment: false association rate phải được báo riêng; nếu quá cao thì tắt auto-link và chỉ hiển thị candidate regions.
- Cleaned audio: không được export nếu file lỗi/clipping vượt policy.

## 5. Human evaluation protocol

- Ít nhất một người hiểu tiếng Ê Đê xác nhận văn bản; tốt nhất có thêm người rà soát độc lập cho các mục quan trọng.
- Đánh dấu dialect/region nếu người cung cấp dữ liệu xác nhận; không tự suy luận dialect từ địa danh hoặc giọng.
- Lưu disagreement thay vì ép hợp nhất âm thầm.
- Người nghe đánh giá original/cleaned theo cùng loudness playback để tránh thiên kiến do file to hơn.

## 6. Regression suite

Mỗi lần đổi OCR/VAD/denoise config phải chạy lại cùng benchmark fixtures. Lưu metric theo model version và config hash. Không chấp nhận update làm giảm chất lượng đáng kể ở một nhóm điều kiện mà không có quyết định rõ ràng.
