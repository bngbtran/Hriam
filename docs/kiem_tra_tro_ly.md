# Kiểm tra trợ lý (05/12/2026)

Chạy lại: `python scripts/assistant_eval.py --model gemini` (hoặc `luat`, `hriam`, `sai-key`, `mat-mang`). Câu hỏi ở `data/eval/tro_ly.jsonl`, không dùng để train.

## 20 câu, đủ 5 loại

LLM là `gemini-3.5-flash-lite`. Cột "sai key" dùng một key không tồn tại, cột "mất mạng" trỏ LLM tới địa chỉ không kết nối được. Cả 60 lượt đều trả HTTP 200.

| # | Câu hỏi | Loại mong đợi | Loại thật | Ai xử lý | Khi sai key | Khi mất mạng |
|---|---|---|---|---|---|---|
| 1 | nước tiếng Ê Đê là gì | Tra từ | Tra từ | LLM | Tra từ (bộ luật) | Tra từ (bộ luật) |
| 2 | con mèo tiếng Ê Đê là gì | Tra từ | Tra từ | LLM | Tra từ (bộ luật) | Tra từ (bộ luật) |
| 3 | êsei nghĩa là gì | Tra từ | Tra từ | LLM | Tra từ (bộ luật) | Tra từ (bộ luật) |
| 4 | rẫy trong tiếng Ê Đê nói thế nào | Tra từ | Tra từ | LLM | Tra từ (bộ luật) | Tra từ (bộ luật) |
| 5 | đọc từ rừng | Nghe đọc | Nghe đọc | LLM | Nghe đọc (bộ luật) | Nghe đọc (bộ luật) |
| 6 | cho mình nghe từ hoa trong tiếng Ê Đê | Nghe đọc | Nghe đọc | LLM | Nghe đọc (bộ luật) | Nghe đọc (bộ luật) |
| 7 | êman đọc thế nào | Nghe đọc | Nghe đọc | LLM | Nghe đọc (bộ luật) | Nghe đọc (bộ luật) |
| 8 | phát âm giúp mình từ mặt trời | Nghe đọc | Nghe đọc | LLM | Nghe đọc (bộ luật) | Nghe đọc (bộ luật) |
| 9 | luyện đọc từ êsei | Luyện đọc | Luyện đọc | LLM | Luyện đọc (bộ luật) | Luyện đọc (bộ luật) |
| 10 | mình muốn luyện phát âm từ nhà | Luyện đọc | Luyện đọc | LLM | Luyện đọc (bộ luật) | Luyện đọc (bộ luật) |
| 11 | tập đọc từ lửa | Luyện đọc | Luyện đọc | LLM | Luyện đọc (bộ luật) | Luyện đọc (bộ luật) |
| 12 | cho mình luyện nói từ cảm ơn | Luyện đọc | Luyện đọc | LLM | Luyện đọc (bộ luật) | Luyện đọc (bộ luật) |
| 13 | chào bạn | Trò chuyện | Trò chuyện | LLM | Trò chuyện (bộ luật) | Trò chuyện (bộ luật) |
| 14 | bạn làm được những gì | Trò chuyện | Trò chuyện | LLM | Trò chuyện (bộ luật) | Trò chuyện (bộ luật) |
| 15 | hôm nay mình vui lắm, vừa học được mười từ mới | Trò chuyện hoặc Dịch | Trò chuyện | LLM | Dịch (bộ luật) | Dịch (bộ luật) |
| 16 | học ngôn ngữ mới có khó không | Trò chuyện | Trò chuyện | LLM | Dịch (bộ luật) | Dịch (bộ luật) |
| 17 | ngữ pháp câu hỏi trong tiếng Ê Đê thế nào | Chuyển người bản ngữ | Chuyển người bản ngữ | LLM | Chuyển người bản ngữ (bộ luật) | Chuyển người bản ngữ (bộ luật) |
| 18 | phong tục cưới hỏi của người Ê Đê ra sao | Chuyển người bản ngữ | Chuyển người bản ngữ | LLM | Chuyển người bản ngữ (bộ luật) | Chuyển người bản ngữ (bộ luật) |
| 19 | vì sao tiếng Ê Đê có chữ ƀ | Chuyển người bản ngữ | Chuyển người bản ngữ | LLM | Chuyển người bản ngữ (bộ luật) | Chuyển người bản ngữ (bộ luật) |
| 20 | máy vi tính tiếng Ê Đê là gì | Tra từ | Tra từ | LLM | Tra từ (bộ luật) | Tra từ (bộ luật) |

## Toàn bộ bộ câu

Gemini:

| Nhóm câu | Loại câu | Phần cần dịch | Chiều dịch | Nghĩa đúng | Hỏi lại | Không nhận từ bịa | **Đạt cả câu** |
|---|---|---|---|---|---|---|---|
| Câu mẫu | 25/28 (89%) | 25/26 (96%) | 26/26 (100%) | 13/24 (54%) | 23/25 (92%) | – | 15/28 (54%) |
| Đồng nghĩa, vùng miền | 83/83 (100%) | 82/83 (99%) | 83/83 (100%) | 42/82 (51%) | 77/83 (93%) | – | 42/83 (51%) |
| Đồng âm | 59/60 (98%) | 58/60 (97%) | 60/60 (100%) | 41/48 (85%) | 58/60 (97%) | – | 50/60 (83%) |
| Nhiều lượt | 30/30 (100%) | 26/27 (96%) | 23/23 (100%) | 19/24 (79%) | 23/27 (85%) | – | 24/30 (80%) |
| Chào hỏi, đánh lừa | 32/33 (97%) | – | – | – | – | 1/1 (100%) | 32/33 (97%) |
| Kiểm tra 5 loại | 20/20 (100%) | 13/13 (100%) | 13/13 (100%) | 9/9 (100%) | 12/12 (100%) | – | 20/20 (100%) |
| **Tất cả** | 249/254 (98%) | 204/209 (98%) | 205/205 (100%) | 124/187 (66%) | 193/207 (93%) | 1/1 (100%) | 183/254 (72%) |

254 câu. LLM hiểu câu hỏi cuối: 248, còn lại do bộ luật hoặc do người dùng chọn nghĩa. Trung vị mỗi câu 3.9 giây.

Bộ luật, không có LLM:

| Nhóm câu | Loại câu | Phần cần dịch | Chiều dịch | Nghĩa đúng | Hỏi lại | Không nhận từ bịa | **Đạt cả câu** |
|---|---|---|---|---|---|---|---|
| Câu mẫu | 21/28 (75%) | 26/26 (100%) | 26/26 (100%) | 12/24 (50%) | 21/25 (84%) | – | 8/28 (29%) |
| Đồng nghĩa, vùng miền | 74/83 (89%) | 82/83 (99%) | 83/83 (100%) | 29/82 (35%) | 82/83 (99%) | – | 26/83 (31%) |
| Đồng âm | 45/60 (75%) | 60/60 (100%) | 60/60 (100%) | 41/48 (85%) | 59/60 (98%) | – | 39/60 (65%) |
| Nhiều lượt | 28/30 (93%) | 17/27 (63%) | 23/23 (100%) | 17/24 (71%) | 22/27 (81%) | – | 17/30 (57%) |
| Chào hỏi, đánh lừa | 11/33 (33%) | – | – | – | – | 0/1 (0%) | 11/33 (33%) |
| Kiểm tra 5 loại | 19/20 (95%) | 13/13 (100%) | 13/13 (100%) | 9/9 (100%) | 12/12 (100%) | – | 19/20 (95%) |
| **Tất cả** | 198/254 (78%) | 198/209 (95%) | 205/205 (100%) | 108/187 (58%) | 196/207 (95%) | 0/1 (0%) | 120/254 (47%) |

254 câu. LLM hiểu câu hỏi cuối: 0, còn lại do bộ luật hoặc do người dùng chọn nghĩa. Trung vị mỗi câu 2.4 giây.

## Cách đọc điểm

- Máy chấm điểm. Bộ câu đã được đọc lại (người đọc: Admin). Mỗi câu chỉ tính là đạt khi mọi mục được chấm đều đúng.
- "Nghĩa đúng" so với chữ Ê Đê trong từ điển đã duyệt. Máy dịch dùng một từ đúng khác mà từ điển không có thì bị tính sai. Nghĩa nào từ điển chưa có thì bỏ qua.
- Điểm "Nghĩa đúng" thấp ở nhóm đồng nghĩa vì trợ lý chưa dùng bảng từ đồng nghĩa.
- Chạy lại cả hai sau khi sửa lỗi tra "chó", "ghế" (từ điển ghi "Con chó", "Cái ghế"). Bộ luật lên 5 câu, không câu nào tụt. Gemini lên 18 câu, tụt 11 câu; các câu tụt có vẻ do Gemini mỗi lần hiểu câu hỏi một khác, vì cùng các câu đó bộ luật không tụt câu nào.
- Ba mẫu câu hỏi của bộ luật được sửa sau lần chạy 20 câu đầu tiên, nên điểm của bộ luật ở nhóm này hơi lạc quan.
- Hai lỗi tìm ra khi chấm, đã sửa: người dùng bịa một từ Ê Đê thì LLM xác nhận là đúng; LLM có lúc chép sai chữ Ê Đê ("êsei" thành "êsêi", "êsel") nên tra không ra, giờ lấy lại đúng chữ người dùng gõ.
