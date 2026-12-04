# Quyết định kỹ thuật

## Phase 0: kiểm tra khả thi (02/12/2026)

| Câu hỏi | Kết quả | Quyết định |
|---|---|---|
| MMS có TTS cho `rad` không? | Không | Fine-tune từ mô hình ngôn ngữ khác |
| MMS có ASR cho `rad` không? | Không, MMS chỉ nhận diện được ngôn ngữ (LID) | Căn khớp bằng mô hình căn chữ đa ngữ, đưa về a–z |
| Fine-tune từ đâu? | Nhóm Chăm không có TTS nào | Đề xuất tiếng Ba Na `mms-tts-bdq`, chờ người bản ngữ nghe |
| OCR nào? | PaddleOCR đúng 36/46 chữ đặc trưng Ê Đê, EasyOCR 0/46 | PaddleOCR cho chữ Ê Đê |

### D1. MMS không có TTS và ASR cho tiếng Ê Đê

`scripts/check_mms.py` kiểm tra kèm đối chứng: `vie` có, `zzz` không. `rad` không có ở cả hai. [Bảng phủ của Meta](https://dl.fbaipublicfiles.com/mms/misc/language_coverage_mms.html) cũng chỉ đánh dấu LID cho `rad`.

### D2. Fine-tune TTS từ tiếng Ba Na (đề xuất)

Brief gợi ý nhóm Chăm, nhưng Jarai, Chăm Đông, Chăm Tây, Ra Glai Bắc và Ra Glai Nam đều không có TTS trong MMS. Các ứng viên còn lại:

| Mô hình | Chữ Ê Đê còn thiếu (trên 38) | CER sơ bộ |
|---|---|---|
| `bdq` (Ba Na) | 3: ƀ č ñ | 0,49 |
| `ace` (Aceh, họ hàng gần nhóm Chăm) | 17 | 0,52 |
| `vie`, đổi chữ sang cách đọc Việt (bản đang chạy trong Hriăm) | không áp dụng | 0,56 |
| `cmo-script_latin` (M'nông) | 3: č ñ w | 0,60 |
| `vie`, đọc thẳng chữ Ê Đê | 13 | 0,70 |
| Mức sàn: `vie` đọc câu tiếng Việt | | 0,30 |

**Cách đo CER:** mỗi mô hình đọc 5 câu lấy từ slide, 3 lần mỗi câu, rồi mô hình căn chữ MMS nghe lại. Chỉ so chữ đã bỏ dấu.

**Giới hạn:** mẫu nhỏ và chênh lệch giữa ba ứng viên đầu cũng nhỏ, nên CER không đủ để chọn. Lý do chính để chọn Ba Na là bộ ký tự gần như đủ. Ba Na thuộc họ Nam Á, không cùng họ với Ê Đê.

**Việc cần làm trước khi chốt:** người bản ngữ nghe file trong `data/interim/phase0_tts/` (tạo lại bằng `python scripts/check_mms.py --synth`). Câu `n` trong danh sách `SENTENCES` ứng với file `<mô hình>_<n>.wav`.

**Chưa kiểm chứng:** với Ba Na, script viết ƀ č ñ thành b c n kèm dấu trăng kết hợp. Đây là phỏng đoán về cách dữ liệu Ba Na được mã hoá.

### D3. PaddleOCR cho chữ Ê Đê

Đo trên 10 vùng chữ từ 8 video, 1.452 ký tự, gồm cả chữ Ê Đê và chữ Việt:

| | EasyOCR (`vi`) | PaddleOCR (`vi`) | PaddleOCR, đổi ˇ thành ˘ |
|---|---|---|---|
| Ký tự đúng | 93,3% | 91,5% | 93,1% |
| Đúng trên 46 chữ chỉ Ê Đê có | 0 | 14 | **36** |
| Thời gian trung vị mỗi ảnh (CPU) | 1,9 giây | 6,5 giây | 6,5 giây |

- PaddleOCR đọc dấu trăng thành dấu móc (ŭ thành ǔ) và ƀ thành ħ. Ê Đê không có nguyên âm mang dấu móc, nên `caron_to_breve` đổi lại được.
- PaddleOCR hay làm mất chữ Việt có dấu ("Trời" thành "Tri"). Cần chữ Việt thì lấy từ EasyOCR.
- Quy tắc đổi dấu được viết sau khi xem chính 10 ảnh này. Nên đo lại trên ảnh mới.
- Đáp án (`scripts/tests/fixtures/ocr_truth.json`) do Claude chép bằng mắt. **Cần một người biết tiếng Ê Đê soát lại.**

### D4. Dữ liệu hiện có chưa train được TTS

*Đã được D8 thay thế: cách căn khớp và số liệu dưới đây là của bản đầu.*

- Repo Hriăm có 2.616 clip cắt từ 11 video, nhưng **0 clip có lời Ê Đê đã duyệt**.
- Audio trộn lời giảng tiếng Việt với tiếng Ê Đê, chưa tách. Con số 1,56 giờ là tổng các clip chờ chép lời, không phải 1,56 giờ tiếng Ê Đê.
- Căn khớp tự động thử trên một video chỉ giữ được 31/175 đơn vị, phần lớn là đoạn rất ngắn. Một phần nguyên nhân là chữ OCR sai, nên cần thử lại với PaddleOCR.

Đây là rủi ro lớn nhất của Target 3. Phase 3 cần có người chép lời sớm.

## Quyết định của nhóm (02/12/2026)

### D5. Từ điển nguồn được coi là đã duyệt

Dữ liệu số hoá từ Từ điển Êđê – Việt (bản chép từ scan và file Excel) vào hệ thống ở trạng thái `verified`, mức `team_approved`.

- Trang Dịch ghi "Từ điển đã duyệt". Nhãn "Chuyên gia xác minh" chỉ dành cho nghĩa do người có vai trò chuyên gia ngôn ngữ duyệt.
- Database đã nhập từ trước được nâng trạng thái khi chạy lại `python -m app.cli import-dictionary`.
- Một từ khớp nhiều mục thì trả đủ các mục. Ví dụ "đi" cho Nao, Êbat, Đuê̆, Đĭ. Có 322 nghĩa tiếng Việt như vậy.
- Chữ OCR từ **video** không thuộc quyết định này, vẫn phải qua người duyệt.
- Giấy phép của cuốn từ điển vẫn ở trạng thái chờ. Duyệt nội dung không thay cho quyền sử dụng sách.

### D6. Làm tiếp trong repo Hriăm

| Brief | Trong Hriăm |
|---|---|
| `config/ede_alphabet.py` | `backend/app/core/ede_alphabet.py`, vì backend deploy riêng lên Hugging Face |
| bảng `entries` | `lexical_entries`, `lexical_senses` (đã có) |
| bảng `suggestions`, `reviews`, `audio_clips` | `backend/app/models/speech.py`, migration `0003` |
| `config/videos.yaml` | `config/videos.yaml` |
| `src/audio_pipeline/` | `scripts/speech_dataset.py`, `scripts/slide_text.py`, `scripts/speech_spot.py` |
| Python 3.11 | 3.12, theo Dockerfile đang chạy |

Database tự chặn đề xuất không có nguồn, và chặn lượt duyệt "Sửa" mà không có nội dung sửa.

### D7. Quyền dùng video

Nhóm xác nhận đã xin phép kênh Ama Sakin. `config/videos.yaml` ghi `permission: true`, và script chỉ tải mục có giá trị này. Mỗi clip trong manifest có `source`, `license`, `consent`.

Còn thiếu:
- Bằng chứng xin phép, lưu vào `docs/permissions/` rồi điền `evidence`.
- Phép dùng **giọng** để train TTS. `voice_consent` đang là `false`; cần hỏi người nói trước Phase 4.

### D8. Lấy data và giọng từ 11 video bài giảng (03/12/2026)

Mục đích là lấy dữ liệu, không làm video. Từ 11 video có hai loại:

| Dữ liệu | File | Số lượng | Vào dự án |
|---|---|---|---|
| Chữ trên slide (Ê Đê, nghĩa Việt) | `data/speech/tts/pairs.jsonl` | 281 cụm, 139 cụm có nghĩa, 191 cụm chưa có trong từ điển | `import-pairs`: hàng chờ duyệt từ điển |
| Giọng đọc đúng cụm đó | `data/speech/tts/manifest.jsonl` và file wav | 350 mẫu, 7,6 phút, 104 cụm khác nhau | `import-clips`: hàng chờ duyệt giọng |

- **Tìm giọng:** mô hình CTC đa ngữ dò từng cụm trên slide trong audio của chính slide đó. Ngưỡng nhận chọn bằng cụm mồi nhử, tỉ lệ ghép nhầm ước lượng không quá 5%. Chưa có người nghe kiểm chứng.
- **Chữ OCR rụng nguyên âm** ("m hĕ?" thay cho "mŏ hĕ?") bị loại. Đã thử tự điền theo ngữ cảnh nhưng ra "mă hĕ?", nên không dùng.
- **Nhận dạng** là xếp hạng câu trong danh sách đã duyệt, không phải chép lời bất kỳ. Giao diện luôn để người nói chọn.
- **Mẫu chưa duyệt** được dùng ngay trên web theo quyết định của nhóm, có nhãn "chưa duyệt". Mẫu bị chấm Sai thì ngừng dùng. Tắt bằng `USE_PENDING_CLIPS=false`. Dữ liệu train (`export-clips`) vẫn chỉ lấy mẫu đã duyệt.
- **Đọc:** ưu tiên giọng người thật (đã duyệt trước), rồi tới mô hình của dự án, cuối cùng là giọng Ba Na. 7,6 phút là ít để train giọng riêng, nên chỉ tinh chỉnh từ giọng Ba Na và chỉ thay khi qua quality gate.
- **Nhận dạng, đo lại 03/12/2026:** 172 mẫu, mỗi mẫu nghe riêng từ file wav như trên web, chọn trong 6.661 câu: đúng câu đầu 88%, đúng trong 5 gợi ý 95%. Trước đó chỉ 27% và 37%, vì mốc thời gian trôi: mô hình trả 999 khung thay vì 1.000 cho mỗi 20 giây, nên mẫu ở cuối video dài bị cắt sớm tới 1,4 giây. Số 92% công bố lần đầu cũng sai, do đo trên kết quả nghe cả video. Số 88% vẫn lạc quan: chỉ một giọng, thu rõ, và mẫu do chính mô hình này chọn. Chưa đo với giọng người khác.

### D9. Trích dữ liệu từ file tải lên (03/12/2026, bản thử)

Trang `/admin/imports` đưa quy trình của D8 lên web: tải file, đọc chữ trên slide, ghép cặp Ê Đê và Việt, dò đoạn đọc, người duyệt từng mục. Dựa trên đặc tả trong `extract_data_from_video`.

- **Không tự duyệt.** Chữ OCR gốc, đề xuất của máy và bản người sửa được lưu riêng. Duyệt xong mới vào từ điển và kho giọng đọc.
- **Xử lý tại máy chủ**, mỗi lần một file, ở tiến trình riêng (`scripts/media_import.py`). OCR và mô hình nghe chạy ở hai tiến trình nối tiếp nhau vì máy 16 GB không đủ RAM cho cả hai.
- **Tốc độ đo trên máy phát triển (CPU):** video 1 phút, 2 slide hết khoảng 2 phút. Video 5 phút, 5 slide hết 18 phút khi máy thiếu RAM.
- **Khác đặc tả:** tải file qua web thay cho quét thư mục; vùng có tiếng tính theo năng lượng thay cho Silero VAD; xuất CSV và ZIP thay cho XLSX. Chưa có gộp và tách mục, hoàn tác, thông tin người nói.
- **Thử trọn luồng trên một video thật (04/12/2026):** bài đếm số `_zG_oTnxMcc`, 6 phút 35 giây, xử lý hết 8 phút 36 giây trên CPU. Tải lên, sửa, nghe, duyệt, bỏ, mở lại, xuất CSV và ZIP, xoá file đều chạy; mã kiểm trong ZIP khớp. Máy ra 30 mục. Trong 12 số trên slide, đọc đúng chữ 11, có đề xuất đoạn đọc 8 (chưa có người nghe kiểm tra), ghép đúng nghĩa 0 vì nghĩa trên slide là chữ số. Phần lớn các mục còn lại là chữ thừa từ thanh công cụ PowerPoint, hộp thoại và phần giới thiệu, người duyệt phải bỏ.
- **Chưa đo** tỉ lệ ghép đúng và tỉ lệ tìm đúng đoạn đọc trên nhiều video.
