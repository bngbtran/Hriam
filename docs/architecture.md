# Kiến trúc MVP

Một backend FastAPI phục vụ cả API và giao diện. Mô hình giọng nói chạy trong cùng tiến trình, nạp khi cần.

```mermaid
flowchart LR
  subgraph data[Dữ liệu giọng nói, chạy trên máy]
    V[Video được phép<br/>config/videos.yaml] --> D[speech_dataset.py<br/>tải, tách slide]
    D --> O[slide_text.py<br/>PaddleOCR, tách Ê Đê/Việt theo màu]
    D --> E[speech_spot.py emit<br/>CTC đa ngữ]
    O --> B[speech_spot.py build<br/>dò cụm, ngưỡng theo mồi nhử]
    E --> B
  end
  B --> R[Người bản ngữ duyệt<br/>/admin/native-review]
  R --> DB[(Postgres)]
  R -->|export-clips| T[Kaggle GPU<br/>fine-tune VITS]
  T -->|quality gate CER, rồi người nghe| M[models/tts-ede]
  subgraph app[Backend]
    A[Trợ lý LangGraph] --> L[Từ điển đã duyệt]
    S[Đọc: bản ghi thật, rồi giọng máy]
    H[Nghe: xếp hạng câu trong danh sách]
    C[Phòng hai thiết bị, WebSocket] --> N[Dịch NLLB hoặc Gemini]
  end
  DB --> app
  M --> S
  A -.trace.-> LF[Langfuse]
  app -.số đo.-> P[Prometheus, Grafana]
```

## Trợ lý

`router → disambiguate → clarify | dictionary → lookup | translate | pronounce | practice → guardrail`, hoặc
`router → general | escalate → guardrail`.

- **Router:** LLM đọc 8 lượt gần nhất và trả JSON: hướng, phần cần dịch (đã thay "từ đó", "câu trên" bằng chữ thật), và nghĩa của từ đồng âm.
  Không có LLM, LLM lỗi, hoặc LLM trả hướng không có thật thì dùng luật (`rules-v2`), vẫn hiểu "còn mẹ thì sao", "đọc từ đó".
- **Từ đồng âm** (`services/senses.py`): nghĩa đoán theo các từ xung quanh hoặc theo LLM. Chưa đủ rõ thì dừng, đưa các nghĩa kèm chữ Ê Đê
  trong từ điển, người dùng bấm hoặc gõ để chọn; chọn xong vẫn đổi lại được. Trước khi dịch máy, từ được viết lại cho rõ nghĩa
  ("Ba tôi" thành "Bố tôi"). Sau khi dịch, nếu chữ của nghĩa đã chọn không có trong bản dịch thì ghi lưu ý.
  Không có LLM thì chỉ biết các từ trong bảng `HOMOGRAPHS` và các mục từ điển có ghi chú nghĩa khác nhau.
- **Chữ Ê Đê chỉ đến từ từ điển đã duyệt hoặc mô hình dịch của nhóm.** LLM không viết chữ Ê Đê, kể cả khi `MT_PROVIDER` cho phép Gemini.
- **Hậu kiểm** chặn từ Ê Đê không có trong kết quả công cụ. Giới hạn: không bắt được từ bịa trùng hình với một âm tiết tiếng Việt.
- **Không có trong từ điển** thì tạo câu hỏi cho người bản ngữ; họ trả lời, người hỏi nhận thông báo.
- Mỗi lượt lưu `trace_id`, các bước, thời gian và đánh giá 👍/👎 vào `agent_turns`. Có cấu hình Langfuse thì gửi thêm sang đó.

## Các đánh đổi

| Quyết định | Được | Mất |
|---|---|---|
| Nghe tiếng Ê Đê bằng cách xếp hạng câu trong danh sách | Có ngay, không cần dữ liệu đã chép lời | Không nhận ra câu ngoài danh sách, nên luôn bắt người nói xác nhận |
| Đọc bằng giọng Ba Na khi chưa có bản ghi thật | Đọc được mọi chữ | Phát âm của tiếng khác, chỉ gần đúng |
| LLM qua API | Không cần GPU | Câu hỏi rời máy chủ; đã che số điện thoại và email trước khi gửi |
| Một tiến trình cho cả API và mô hình | Dễ vận hành trên VPS 8 GB | Nhiều người nói cùng lúc sẽ phải xếp hàng |
| Train trên Kaggle, chạy trên CPU | Miễn phí | Cập nhật giọng là thao tác tay |
