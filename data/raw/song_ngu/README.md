# Câu song ngữ Ê Đê – Việt thu thập thêm

Các cặp câu lấy từ nguồn ghi trong [docs/data_sources.csv](../../../docs/data_sources.csv). **Chưa câu nào được người bản ngữ duyệt, nên chưa dùng để train.** Không script train nào đọc thư mục này.

## Hiện có 9.151 cặp dùng được, mục tiêu là 2.000

File có 9.510 dòng, trong đó 359 dòng YPHIC đã bị loại (`trang_thai` là `bo`).

| Nguồn | Số cặp | Giấy phép | Độ tin cậy (`tin_cay`) |
|---|---|---|---|
| Ví dụ trong từ điển Êđê – Việt, ededic.thaiphong.net | 8.647 | Chưa xin phép | Cao: người soạn từ điển viết. Nhiều cụm từ và câu ngắn |
| Slide video "Học Tiếng Ê-Đê" của Ama Sakin | 95 | Chủ kênh cho phép, dùng trong môn học | Cao: câu nói hằng ngày |
| Sử thi: khan Đăm Săn, Xing Nhã, Khing Ju | 78 | Chưa xin phép | Cao, nhưng là lời văn cổ và bản dịch thoát ý |
| Tục ngữ Ê Đê, Trường ĐH Tây Nguyên | 46 | CC BY 4.0 | Cao, lời dịch thoát ý |
| Bài học trên ededic.thaiphong.net | 22 | Chưa xin phép | Cao: câu nói hằng ngày |
| NIRVLab/rhade-vietnamese-mt, phần giáo trình cũ | 240 | CC BY-NC 4.0 | Vừa: hội thoại thật nhưng chính tả cũ (`sonăk`, `sorăng`, "Radê") |
| Câu ví dụ trong Wiktionary tiếng Việt | 23 | CC BY-SA 4.0 | Vừa: do người đóng góp viết |
| YPHIC/rhade_ttt_model_v01 (Hugging Face) | 359, đã loại | OpenRAIL++ | Thấp: nhiều câu ghép theo mẫu, có vẻ do máy tạo |

Trong 9.151 cặp có 7.708 cặp có từ 4 từ Ê Đê trở lên. Nhóm quyết định dùng cả nguồn chưa xin phép, trong phạm vi môn học; cột `giay_phep` ghi rõ từng dòng để sau này lọc ra được.

Muốn có thêm sử thi, nên mượn các tập sử thi Êđê trong *Kho tàng sử thi Tây Nguyên* rồi scan: chưa tìm thấy bản song ngữ toàn văn tải được.

## Các file

| File | Nội dung |
|---|---|
| `song_ngu.tsv` | Kết quả: `ma`, `ede`, `vi`, `nguon`, `vi_tri` (link kèm giây, hoặc mã dòng), `giay_phep`, `tin_cay`, `trang_thai` |
| `mau_100_cau.tsv` | 100 cặp lấy ngẫu nhiên, kèm kết quả chấm |
| `mau_yphic_50_cau.tsv` | 50 cặp YPHIC chấm riêng |
| `ama_sakin_chep_tay.tsv` | Chữ trên slide, đọc bằng mắt từ hình trong video; có mã video và giây |
| `su_thi.tsv`, `tuc_ngu.tsv` | Sử thi và tục ngữ kèm số trang |
| `ededic.tsv`, `ededic_bai_hoc.tsv` | Ví dụ trong từ điển (kèm mục từ) và câu trong bài học. `ededic.tsv` gồm cả câu đã có trong dữ liệu cũ |
| `nirv_giao_trinh.tsv` | Câu giáo trình cũ chọn từ NIRVLab, kèm số dòng trong bộ gốc |
| `yphic_giu.txt` | Mã các dòng YPHIC được giữ |

Tạo lại `song_ngu.tsv` và `mau_100_cau.tsv`: `python scripts/collect_bilingual.py`. Mẫu đã được chấm nên script dừng lại để không ghi đè; muốn chạy thì sao lưu `mau_100_cau.tsv` rồi thêm `--force`. Thu lại `ededic.tsv`: `python scripts/collect_ededic.py`, mất khoảng 2–3 giờ.

## Kết quả chấm mẫu

Máy chấm, **không phải người bản ngữ**: Claude đọc từng cặp, đối chiếu từ điển đã duyệt, các câu khác trong kho và bản dịch của mô hình `ede2vi`. Cách này bắt được từ dùng sai nghĩa, nhưng không đánh giá được câu có tự nhiên hay không.

| Mẫu | Đúng | Sai | Chưa rõ |
|---|---|---|---|
| `mau_100_cau.tsv`: 100 cặp ngẫu nhiên từ mọi nguồn | 87 | 2 | 11 |
| `mau_yphic_50_cau.tsv`: 50 cặp YPHIC | 38 | 8 | 4 |

- "Chưa rõ" là câu có từ không tìm được bằng chứng ở nơi khác, hoặc nghĩa không khớp hẳn với từ điển. Lý do ghi ở cột `ghi_chu`.
- Mẫu 100 cặp có 2 câu chắc chắn sai, dưới mức 5. Nếu hơn 3 trong 11 câu chưa rõ cũng sai thì mẫu không đạt, nên cần người bản ngữ xem 11 câu này trước.
- YPHIC sai 16% nên cả 359 cặp chuyển sang trạng thái `bo`.
- Câu sai trong từ điển ededic là lỗi gõ tiếng Việt ("dâng" thay vì "dần"), đã sửa cùng hai lỗi gõ khác.

## Cách duyệt tiếp

1. Người bản ngữ xem các dòng `chua_ro` và `sai` trước, sửa cột `dung_sai` và ghi tên mình vào `nguoi_doc`.
2. Trong `song_ngu.tsv`, đổi `trang_thai` từ `cho_duyet` thành `da_duyet` hoặc `bo`. Sửa thẳng câu nếu cần.

## Đã xử lý thế nào

- Chuẩn hoá Unicode và dấu nháy, đổi dấu ˇ gõ nhầm trên nguyên âm thành ˘, kiểm tra bảng chữ bằng `backend/app/core/ede_alphabet.py`.
- Bỏ câu Ê Đê đã có trong `data/dataset` và `data/dataset_noi`, và câu có nghĩa trùng 200 câu kiểm tra hội thoại.
- **Ama Sakin:** bỏ từ đơn, câu có chữ số hoặc chữ ngoài bảng chữ Ê Đê, và hai chỗ slide tự mâu thuẫn (số người trong nhà; "wăn" lúc là bận, lúc là rảnh). Câu có nhiều lựa chọn (Bình/Y Moan) chỉ lấy một. Chỗ phông chữ làm mất dấu thì sửa theo từ điển, ví dụ "biă" thành "ƀiă".
- **Từ điển ededic:** chỉ lấy ví dụ có từ 3 từ Ê Đê trở lên. Bỏ câu có chữ ngoài bảng chữ, dấu ngoặc, nhiều cách viết trong một dòng, và câu thô tục. Trang ghi ngược hai thứ tiếng thì đổi lại. Còn một số lỗi gõ của trang và câu về chiến tranh, chính trị.
- **Sử thi:** 71 cặp là lời thoại khan Đăm Săn, đọc bằng mắt từ ảnh trang luận án của Phạm Thị Xuân Nga (2019), bỏ tên người nói. Vài đoạn dài tách thành hai cặp. 7 cặp lấy từ bài của Nguyễn Minh Hoạt và Nguyễn Thị Thanh Huyền (2023): bản in mất dấu Ê Đê nên dấu được phục hồi theo từ điển, **cần người bản ngữ xem kỹ**; vài cặp chỉ lấy một phần câu.
- **Tục ngữ:** chuyển từ font cũ sang Unicode và sửa vài lỗi gõ rõ ràng, ví dụ "ea" thành "êa".
- **NIRVLab:** bỏ câu Kinh Thánh, tin tức có từ Ê Đê lạ, câu của tiếng khác và câu dịch lệch. Không dùng HeyDunaX/rhade-vi-delete-original: đó là bộ NIRVLab bị xoá bớt từ để nhân số lượng, câu không còn đúng.
- **YPHIC:** từ 10.101 dòng còn 359.
  - Bỏ câu trùng hoặc gần trùng, câu ghép theo mẫu, và câu có từ Ê Đê không có trong dữ liệu của mình.
  - Bỏ câu về chính trị, tôn giáo, hoặc nói về chính việc dạy máy.
  - Bỏ câu vô nghĩa và câu dùng "hlơr" (nóng) sai nghĩa. Chỉ đọc nghĩa tiếng Việt và so từ; chưa có người Ê Đê đọc.
  - Đổi "buôn" thành "ƀuôn".

Khi dùng lại, phải ghi nguồn. Phần Wiktionary giữ giấy phép CC BY-SA 4.0. Phần YPHIC kèm các điều kiện sử dụng của OpenRAIL++.
