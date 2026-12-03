# 01 — Product Requirements Document (PRD)

## 1. Tổng quan

**Tên:** Ê Đê Video Dataset Builder  
**Loại sản phẩm:** ứng dụng desktop/local web app có backend xử lý media.  
**Mục đích:** biến video dạy tiếng Ê Đê thành dữ liệu có cấu trúc: văn bản Ê Đê, phần nghĩa tiếng Việt, audio phát âm gốc và bản audio đã làm sạch.

Đây không phải dịch vụ tải video hay hệ thống dịch tự động. Người dùng tự chuẩn bị video. Ứng dụng hỗ trợ trích xuất, tổ chức và căn chỉnh ở mức có thể, sau đó cho con người kiểm tra trước khi xác nhận.

## 2. Vấn đề cần giải quyết

Quy trình thủ công phải xem video, ghi từ/câu, tìm đoạn giáo viên đọc, cắt audio, làm sạch, đặt tên file và ghép với văn bản. Việc này tốn thời gian, dễ lệch timestamp, trùng file và khó truy vết nguồn.

Video bài giảng có nhiều bố cục và cách đọc:

1. Một từ/cụm từ trên slide, giáo viên đọc riêng.
2. Nhiều mục Ê Đê–Việt trên một slide, giáo viên đọc lần lượt.
3. Giáo viên đọc câu/đoạn liên tục, không dừng giữa các từ.
4. Một video trộn nhiều cách; có thể có giải thích, lặp lại, đọc lại hoặc chuyển slide.

Vì vậy không thể dùng một quy tắc cắt cố định cho toàn bộ video.

## 3. Mục tiêu

### MVP

- Quét video trong `Input/`, đọc metadata, phát hiện lỗi/trùng và hỗ trợ resume.
- Phát hiện cảnh/slide thay đổi, lấy frame đại diện và tránh xử lý lặp slide giữ lâu.
- OCR chữ trên slide; lưu text box, tọa độ và confidence.
- Phân loại bố cục: một mục, nhiều dòng song ngữ, câu/đoạn, phụ đề, không rõ.
- Đề xuất cặp Ê Đê–tiếng Việt theo bố cục; đánh dấu trường hợp không chắc.
- Trích audio track thành bản làm việc lossless; phát hiện vùng lời nói và khoảng lặng.
- Hỗ trợ bốn kiểu đọc đã nêu; phân loại theo từng đoạn, không theo toàn video.
- Xuất text candidates ra XLSX/CSV để người dùng hoặc model khác lọc.
- Có Review Studio: nghe, xem waveform, kéo start/end, loop, split/merge, sửa text và ghép audio với từ/câu.
- Tạo `original` và `cleaned` cho segment đã duyệt.
- Xuất dataset và manifest có provenance.

### Ngoài phạm vi MVP

- Tự tải video từ YouTube hoặc nền tảng khác.
- Upload media lên cloud/API trả phí.
- Tự động dịch Ê Đê sang tiếng Việt.
- Tự sửa chính tả Ê Đê nếu chưa có chuẩn được người dùng xác nhận.
- Cam kết ASR/forced alignment chính xác cho tiếng Ê Đê.
- Tạo giọng Ê Đê tổng hợp để giả làm giọng giáo viên.
- Tự động xuất bản dataset lên nền tảng ngoài.

## 4. Người dùng và nhu cầu

### Người xây dựng dataset
- Xử lý nhiều video theo batch.
- Xem toàn bộ chữ trích xuất ở Excel/CSV.
- Biết record đến từ video nào, slide nào và thời điểm nào.
- Giữ audio gốc và có thêm audio sạch.

### Người duyệt dữ liệu
- Không muốn nhập timestamp bằng tay.
- Nhìn waveform, kéo ranh giới, phát lặp đoạn chọn.
- So sánh original/cleaned.
- Sửa OCR, đánh dấu không chắc chắn và từ chối candidate.

### Coding agent/model hỗ trợ
- Đọc dữ liệu JSON/CSV/XLSX có schema ổn định.
- Dùng API và job id để xử lý có thể tiếp tục.
- Không suy đoán khi thiếu bằng chứng.

## 5. Nguyên tắc sản phẩm

1. **Local-first:** xử lý local; runtime mặc định không network egress.
2. **Human-in-the-loop:** tự động đề xuất, con người xác nhận.
3. **Provenance-first:** mọi record truy ngược được video nguồn và timestamp.
4. **Non-destructive:** không ghi đè input.
5. **Uncertainty is data:** confidence thấp phải được thể hiện.
6. **Separate artifacts:** original, cleaned và synthetic không trộn lẫn.
7. **Batch + resume:** dừng/tiếp tục không tạo duplicate.

## 6. User journey

1. Người dùng đặt video vào `Input/`.
2. Mở app, chọn Scan Input.
3. Hệ thống tạo danh sách video: thời lượng, độ phân giải, audio track, fingerprint.
4. Chọn video và Analyze.
5. Hệ thống phân tích slide/frame, OCR, audio/VAD và tạo candidates.
6. Hệ thống xuất `candidates.xlsx`/`candidates.csv`.
7. Người dùng vào Review Studio, xem slide, văn bản OCR và waveform.
8. Người dùng chọn vùng audio, chỉnh start/end, nghe lại, liên kết với mục Ê Đê hoặc cả câu.
9. Người dùng duyệt văn bản và chọn tạo bản cleaned.
10. Hệ thống tạo artifact original/cleaned, lưu manifest.
11. Người dùng export dataset đã duyệt.

## 7. KPI

Không đặt tỷ lệ chính xác giả định trước khi benchmark tiếng Ê Đê. Theo dõi:

- Tỷ lệ video scan thành công.
- Tỷ lệ slide/frame deduplicate đúng.
- OCR confidence và tỷ lệ OCR phải sửa.
- Tỷ lệ cặp Ê Đê–Việt được accept.
- Candidate audio accept/adjust/reject.
- Sai số ranh giới sau duyệt nếu có ground truth.
- Thời gian xử lý trên mỗi phút video.
- Tỷ lệ resume thành công.
- Tỷ lệ segment có đủ original + cleaned.

## 8. Điều kiện thành công MVP

Người dùng xử lý video end-to-end: scan → OCR → export candidates → chỉnh waveform → approve → export dataset, không cần tự nhập timestamp. Trường hợp AI không chắc phải được đánh dấu rõ và có thể sửa mà không mất provenance.
