# Bài viết về văn hoá Ê Đê

Mỗi file là một bài trên trang Văn hoá. Đưa vào web (chạy trong `backend/`):

```bash
python -m app.cli migrate
python -m app.cli import-culture
```

Bài vào web ở trạng thái **chờ duyệt**. Người duyệt (vai trò `language_expert` hoặc `admin`) mở trang Văn hoá, đọc bài rồi bấm "Phê duyệt xuất bản". Người duyệt nên khác người viết. Chạy lại lệnh sẽ cập nhật bài còn chờ duyệt, không đụng bài đã duyệt hoặc bị từ chối.

## Quy tắc

- 200–500 chữ, viết bằng lời của mình, không chép nguyên văn nguồn, không dùng máy dịch.
- Bài nào cũng ghi nguồn: `- Tên bài | Nơi đăng, ngày | link`.
- Câu tiếng Ê Đê lấy nguyên văn từ `data/raw/song_ngu/`, không tự đặt.
- `nghi_le: co` là bài nói về nghi lễ, phải hỏi người bản ngữ trước khi duyệt. Web hiện cảnh báo cho người duyệt. Không ghi lời khấn và trình tự cúng.
- `danh_muc`: `daily_life`, `custom`, `history`, `story`, `song`, `proverb_idiom`, `term`, `other`.

Viết bài mới: chép một file có sẵn rồi sửa, giữ đúng các mục `## Câu tiếng Ê Đê` và `## Nguồn`.
