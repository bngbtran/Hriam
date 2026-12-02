# Dữ liệu giọng nói từ video YouTube

Script [scripts/speech_dataset.py](../../../scripts/speech_dataset.py) dựng clip giọng nói tiếng Ê Đê từ video YouTube, kèm chữ đọc được trên hình (OCR). Mục đích là làm dữ liệu cho ASR, TTS và thư viện phát âm.

## Cài đặt

```bash
conda activate msa
pip install torchvision --index-url https://download.pytorch.org/whl/cpu   # cùng kho với torch, không đổi bản torch
pip install -r requirements-speech.txt
```

ffmpeg đi kèm gói `imageio-ffmpeg`, không cần cài riêng. Lần đầu chạy OCR, EasyOCR tự tải mô hình về máy (khoảng 100 MB).

## Chạy

Khai báo video hoặc playlist trong [config/videos.yaml](../../../config/videos.yaml). Script chỉ tải mục có `permission: true`. `voice_consent` là phép dùng giọng để train, khác với phép dùng video. Sau đó chạy:

```bash
python scripts/speech_dataset.py download
python scripts/speech_dataset.py region      # tự dò vùng chữ; xem ảnh data/interim/speech/<id>/preview_*.png
python scripts/speech_dataset.py ocr
python scripts/speech_dataset.py segment
python scripts/speech_dataset.py report
```

Muốn chạy một lần cả 5 bước thì dùng lệnh `all`.

Mỗi dạng video cần tham số khác nhau:

| Dạng video | Tham số |
|---|---|
| Bản tin, phụ đề chữ trắng/vàng ở đáy khung | Mặc định |
| Bài giảng dạng slide, chữ màu trên nền phẳng | `region --region 0,1,0,1` (cả khung) hoặc vùng chữ cụ thể; `ocr --mask contrast`; `report --min-dur 0.6` |
| Slide từng chữ hay từng từ (bảng chữ cái) | Như trên, thêm `segment --max-dur 3` và `report --min-dur 0.4 --max-dur 3` |

Ở bước OCR, mỗi khi có chữ mới hiện ra, script chỉ đọc **vùng chữ mới**. Ảnh khung hình trong `data/interim/speech/<id>/frames/` có khung đỏ đánh dấu vùng đó. Nếu slide hiện từng dòng đúng lúc giáo viên đọc, thì dòng mới chính là nội dung của đoạn audio đó.

Ví dụ với video bảng chữ cái `j-SmDdj0yxU`, chữ nằm ở cột trái:

```bash
python scripts/speech_dataset.py region --video j-SmDdj0yxU --region 0,1,0,0.285
python scripts/speech_dataset.py ocr --video j-SmDdj0yxU --mask contrast
python scripts/speech_dataset.py segment --video j-SmDdj0yxU --max-dur 3
python scripts/speech_dataset.py report --min-dur 0.4 --max-dur 3
```

## Kết quả

| File | Nội dung |
|---|---|
| `data/speech/clips/<id>/*.wav` | Clip 16 kHz mono |
| `data/speech/manifest.jsonl` | Mỗi dòng một clip: `audio`, `start`/`end`, `ocr_text` (chữ máy đọc), `new_text` (dòng mới hiện ra), `ede_ocr`/`vi_ocr` (gợi ý tách từ `new_text`), `ocr_conf`, `frame`, `aligned`, `ede`/`vi` (bản người đã duyệt, đang trống), `status`, `group`, `dup_of` |
| `data/speech/review.tsv` | Bảng chép lời cho người bản ngữ: nghe clip, xem ảnh, sửa cột `ede` và `vi` (đã điền sẵn gợi ý). Mở bằng Excel hoặc Google Sheets |
| `data/speech/stats.json` | Số giờ, số clip theo trạng thái, thống kê từng video |

Ý nghĩa cột `status`:

| Giá trị | Ý nghĩa |
|---|---|
| `ok` | Clip khớp một câu chữ trên hình |
| `needs_transcript` | Clip là một phần của đoạn dài; chữ OCR chỉ là ngữ cảnh, cần nghe và chép lời |
| `low_conf` | Khung hình không đọc được chữ, thường là đoạn mở đầu hoặc chuyển cảnh |
| `too_short` / `too_long` | Clip quá ngắn hoặc quá dài |
| `duplicate` | Trùng bản ghi âm của clip `dup_of`, thường do video ghép |

**Lưu ý.** Chữ OCR không phải lời Ê Đê của clip:
- Với bản tin, đó là phụ đề tiếng Việt, tức bản dịch.
- Với bài giảng, đó là nội dung slide (chữ cái, từ ví dụ, nghĩa).

Vì vậy cột `ede` luôn cần người chép lại thì mới train được ASR và TTS.

`group` là một khối liền mạch trong video, ngắt khi có khoảng trống trên 8 giây. Khi chia train/test thì chia theo `group`, để cùng một đoạn không nằm ở cả hai tập.

## Tách và sửa gợi ý Ê Đê – Việt

- **Tách cặp:** dòng có `:` thì tách theo dấu đó. Nếu không, dựa vào dấu thanh: tiếng Việt có dấu huyền, sắc, hỏi, nặng; tiếng Ê Đê không có, mà có dấu trăng (ĕ ĭ ŏ ŭ), dấu móc (č), ƀ, ñ. Phần Việt bắt đầu sau từ Ê Đê cuối cùng, ưu tiên ngay sau dấu câu hoặc ở từ viết hoa.
- **Sửa chữ Ê Đê:** mỗi từ OCR được so với kho khoảng 7.300 từ trong `data/dataset/` (Kinh Thánh và từ điển). Từ nào chưa có trong kho mà khi bỏ dấu lại trùng với một từ trong kho, thì được thay bằng từ có dấu gần nhất. Ví dụ "Pĩt" thành "Pĭt", "Kcok" thành "Kčok", "Hmư" thành "Hmư̆", "Ceh" thành "Čeh". Cách này vẫn có lúc chọn nhầm, ví dụ "Kềc" thành "Kêč" thay vì "Kĕč", nên người duyệt vẫn cần xem lại.

## Giới hạn đã biết

- EasyOCR đọc chữ tiếng Việt tốt, nhưng đọc sai chữ Ê Đê có dấu trăng: Ĕ, Ŏ, Ŭ, Ĭ, Č, Ƀ, Ê̆, Ô̆, Ơ̆, Ư̆. Kho từ sửa được một phần. Phần còn lại cần LLM đọc ảnh hoặc người duyệt.
- **Playlist "Học Tiếng Ê-Đê" đều là bài giảng PowerPoint.** Phần lớn hiện cả slide một lúc, và giáo viên đọc cả slide trong 10–60 giây. Vì vậy hình ảnh không cho biết dòng nào ứng với giây nào, và clip được đánh dấu `needs_transcript`, kèm chữ của cả slide làm ngữ cảnh. Bước tiếp theo là **forced alignment**: căn chữ trên slide vào audio bằng một mô hình căn chữ–âm (ví dụ MMS_FA của torchaudio).
- OCR chạy trên CPU mất khoảng bằng thời lượng video khi slide nhiều chữ, vì mỗi slide mới phải đọc cả khung.
- Đoạn video quay màn hình PowerPoint ở chế độ soạn thảo cho ra chữ rác. Phần lớn bị loại nhờ `ocr_conf` thấp.
- Clip `too_long` thường là đoạn nhạc nền hoặc nói liền không ngắt.
- Thư mục `videos/`, `data/interim/speech/` và `data/speech/clips/` không đưa vào git (xem `.gitignore`); sau này sẽ quản lý bằng DVC.
