# Câu hội thoại Việt – Ê Đê

Thư mục này chứa câu nói hằng ngày do người bản ngữ dịch. Đây là nguồn quan trọng nhất để mô hình dịch tự nhiên, vì phần lớn dữ liệu hiện có là Kinh Thánh. Chỉ khoảng 1.000 câu tốt đã giúp mô hình nói tự nhiên hơn rõ rệt.

## Các file

| File | Nội dung |
|---|---|
| `cau_can_dich.txt` | 800 câu cần dịch: 20 chủ đề, mỗi chủ đề 40 câu. Dịch xong dùng để train. |
| `cau_kiem_tra.txt` | 200 câu kiểm tra: 20 chủ đề, mỗi chủ đề 10 câu. **Không dùng để train.** |
| `cau_dong_am.tsv` | 120 câu (nằm trong hai file trên) có từ nhiều nghĩa hoặc từ vùng miền, kèm nghĩa đúng trong câu đó. |
| `cau_them_tatoeba.tsv` | 20.026 câu thêm, chỉ có tiếng Việt, do người dùng Tatoeba viết. Cột `cau`, `ma_tatoeba`, `nguoi_viet`. |
| `mau.tsv` | File mẫu để điền bản dịch. |

1.000 câu dài 3–15 từ, không câu nào trùng nhau. Câu do nhóm soạn với sự hỗ trợ của AI, chỉ có tiếng Việt; phần Ê Đê phải do người dịch.

**Dịch 1.000 câu trước, rồi mới tới `cau_them_tatoeba.tsv`.** File thêm xếp câu có từ thông dụng lên trên, nên dịch từ trên xuống và dừng lúc nào cũng được. Câu lấy từ [Tatoeba](https://tatoeba.org), giấy phép CC BY 2.0 FR: khi công bố phải ghi nguồn và tên người viết. Đã lọc tự động còn câu 3–15 từ, bỏ câu có tên riêng nước ngoài, từ hiếm hoặc gõ sai, chuyện bạo lực, chính trị, tôn giáo, câu gần giống nhau và câu trùng 1.000 câu trên. Chưa ai đọc hết, gặp câu lạ thì bỏ qua. Tạo lại: `python scripts/collect_tatoeba.py`.

Người đọc lại câu tiếng Việt: *chưa có, ghi tên và ngày vào đây sau khi đọc*.

## Cách đóng góp

1. Chép `mau.tsv` thành file mới, ví dụ `nguoi_dich_hhen.tsv`. Mở bằng Excel, Google Sheets hoặc trình soạn thảo văn bản.
2. Mỗi dòng một cặp câu. Các cột cách nhau bằng phím Tab:
   - `vi`: câu tiếng Việt.
   - `ede`: câu tiếng Ê Đê, viết đúng dấu (ŏ, ĕ, ŭ, ƀ, č, ñ…).
   - `nguoi_dich`, `ghi_chu`: không bắt buộc.
3. Câu cần dịch có sẵn trong `cau_can_dich.txt`, `cau_kiem_tra.txt` và `cau_them_tatoeba.tsv`; có thể thêm câu khác. Chép nguyên câu, không sửa chữ.
4. Trước khi dịch, tìm câu trong `cau_dong_am.tsv` xem có từ dễ hiểu nhầm không. Ví dụ: "Ba tôi làm thợ xây." thì "ba" là bố, không phải số 3.
5. Khi xuất từ Google Sheets, chọn định dạng "Tab-separated values (.tsv)".

Cũng có thể dùng file `.jsonl`, mỗi dòng `{"vi": "...", "ede": "..."}`.

## Lưu ý

- Chỉ đưa vào câu do người biết tiếng Ê Đê dịch hoặc kiểm tra. Không dùng câu do máy dịch.
- Dịch theo cách nói tự nhiên, không cần sát từng chữ.
- Một câu có nhiều cách nói thì ghi mỗi cách một dòng.
- `scripts/build_daily.py` luôn đưa các câu trong `cau_kiem_tra.txt` vào tập test. Với các câu còn lại, script chia thêm khoảng 10% làm test và 10% làm dev, để đo xem mô hình dịch văn nói tốt đến đâu.
