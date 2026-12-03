# 04 — Media & AI Pipeline Specification

## 1. Pipeline tổng thể

Pipeline phải xử lý bốn kiểu đọc trong cùng một video; không gán một chế độ duy nhất cho cả video. Phân loại theo từng time window/slide.

```mermaid
flowchart TD
  A[Video file] --> B[ffprobe metadata]
  B --> C[Scene cut + visual change]
  C --> D[Frame sampling + slide dedup]
  D --> E[OCR text blocks]
  E --> F[Layout classification]
  F --> G[Bilingual row/column pairing]
  B --> H[Extract audio master WAV]
  H --> I[VAD + energy + pause profile]
  G --> J[Reading-style hypothesis]
  I --> J
  J --> K[Audio candidate generation]
  K --> L[Human waveform review]
  L --> M[Original crop]
  L --> N[Cleaned crop]
  M --> O[Approved dataset]
  N --> O
```

## 2. Video ingest và probe

Input root là `Input/`; extensions cấu hình ban đầu: `.mp4`, `.mkv`, `.mov`, `.webm`, `.avi`, `.m4v`. App không tải/crawl playlist.

Probe output: `video_id`, filename, relative path, SHA-256, size, duration, width/height, frame rate, codecs, audio stream metadata và import time.

Edge cases:
- Không audio: vẫn chạy OCR, `audio_status=NO_AUDIO`.
- Nhiều audio track: lưu stream index; user chọn hoặc chọn track đầu tiên decode được có warning.
- VFR: dùng presentation timestamp từ decoder/ffprobe, không tính timestamp chỉ bằng frame index / nominal FPS.
- File lỗi: giữ record với `PROBE_FAILED`; batch tiếp tục các video khác.

## 3. Slide/scene change detection

Không dựa duy nhất vào scene detector. Kết hợp:
1. Scene cut detector tìm cut/fade.
2. Visual frame difference/histogram/perceptual hash phát hiện thay đổi nội dung.
3. OCR-text similarity xác định slide giống nhau dù camera zoom/crop nhẹ.
4. Sampling bổ sung trong scene dài để bắt animation hoặc nội dung thay đổi trên cùng slide.

### Quy tắc lấy frame

- Lấy frame sau vùng transition ổn định, tránh frame đang fade.
- Slide giữ lâu: lấy mẫu thưa, OCR so với slide trước; chỉ tạo slide version mới nếu text/layout/hình ảnh đổi đủ lớn.
- Slide xuất hiện lại sau một khoảng thời gian: có thể lưu `slide_instance` mới trỏ về cùng `slide_fingerprint`.
- Lưu timestamp chính xác của từng frame.

Output: `slide_instance_id`, `start_time`, `end_time`, representative frame path, thumbnail path, frame hash, OCR text hash, change reason, detection confidence.

## 4. OCR và layout

### OCR output contract

```json
{
  "block_id": "ocr_0001",
  "slide_instance_id": "slide_0001",
  "text_raw": "...",
  "confidence": 0.91,
  "bbox": {"x": 120, "y": 200, "width": 600, "height": 52},
  "polygon": [[120,200],[720,200],[720,252],[120,252]],
  "engine": "paddleocr",
  "engine_version": "configured-version",
  "language_hint": "latin",
  "needs_review": false
}
```

Giữ raw output. Không overwrite `text_raw` khi người dùng sửa.

### Preprocessing

- Giữ original frame.
- Tạo derivative grayscale/contrast/sharpen/resize để OCR thử nghiệm.
- Có thể chạy 2 preset OCR và so sánh, không chạy lặp vô hạn.
- Không tự loại dấu hoặc thay ký tự tương tự.

### Layout classification

- **Hai cột:** nhóm theo trục X, ghép block ở cùng hàng hoặc vùng tương ứng.
- **Song ngữ hai dòng:** ghép dòng liền kề có căn lề/độ rộng tương thích.
- **Nhiều hàng:** row groups dựa trên vertical overlap và baseline distance.
- **Một cột nhiều câu:** reading order theo vị trí; language assignment cần review.
- **Subtitle:** text vùng dưới thay đổi theo thời gian; không coi là slide list.

### Ghép Ê Đê và tiếng Việt

Ưu tiên evidence:
1. Căn chỉnh hình học rõ (cùng hàng/two columns có header).
2. Nhãn ngôn ngữ in trên slide.
3. Template cặp lặp ổn định qua nhiều slide.
4. Heuristic vị trí, độ dài text và typography.

Không phân loại ngôn ngữ chỉ vì “trông giống Ê Đê”. Nếu mơ hồ, giữ `language_role=UNKNOWN`.

## 5. Text candidates và spreadsheet

Slide có năm cặp có thể tạo năm records. Dòng chưa pair được vẫn export; không tự tạo translation.

Cột đề xuất:
- `video_id`, `video_filename`
- `slide_instance_id`, `slide_start_time`, `slide_end_time`
- `row_index`, `layout_type`
- `ede_text_raw`, `vietnamese_text_raw`
- `ede_text_corrected`, `vietnamese_text_corrected`
- `ede_ocr_confidence`, `vi_ocr_confidence`, `language_role_confidence`
- `bbox_json`, `pairing_method`, `review_status`, `review_note`

## 6. Audio extraction

- Dùng FFmpeg decode stream được chọn sang PCM WAV.
- Lưu `source_audio_master.wav` hoặc chunk master nếu video dài.
- Không denoise master.
- Lưu source stream index, codec, sample rate, channel count, resample settings và offset.
- Nếu source stereo, giữ bản stereo master; tạo mono derivative cho VAD. Không bỏ một channel trước khi nghe/kiểm tra nếu hai kênh khác nhau.

## 7. VAD, silence và speech regions

Silero VAD đề xuất vùng có lời nói. Tham số threshold, min speech duration, min silence duration và padding cần tune bằng video thực tế.

Tính thêm short-time RMS/energy và vùng low-energy để hỗ trợ pause. Không dùng energy một mình vì âm nhỏ, bật hơi hoặc noise có thể gây sai.

Output:

```json
{
  "speech_region_id": "sr_001",
  "start_time": 12.34,
  "end_time": 13.98,
  "vad_confidence": 0.86,
  "leading_silence_ms": 180,
  "trailing_silence_ms": 420,
  "source": "silero_vad",
  "kind": "speech_region"
}
```

Đây là `speech_region`, không phải word-level timestamp.

## 8. Reading-style detection

Phân loại theo vùng; evidence và confidence phải lưu lại.

### `WORD_BY_WORD`
Một item trên slide hoặc item thay đổi tuần tự; speech islands ngắn; pause tương đối rõ; sequence phù hợp thứ tự item. Candidate: speech region ↔ item. Cho phép nhiều lần đọc lại cùng item.

### `ITEMS_ON_SLIDE`
Slide có nhiều row pair; audio có speech turns lần lượt; thứ tự lời phù hợp thứ tự list. Candidate theo turn nếu có pause. Nếu một turn đọc 2–3 item, tạo group candidate thay vì ép một-to-một.

### `CONTINUOUS_SENTENCE`
Slide hiển thị câu/đoạn, audio kéo dài, ít pause nội bộ. Candidate mặc định là cả câu/đoạn. Không chia đều tổng thời lượng cho từng từ.

### `MIXED`
Tạo nhiều reading-style segment theo slide/window. User đổi class trong UI. Confidence thấp thì `UNKNOWN`.

Record: `reading_style`, `confidence`, `evidence_json`, `time_range`, `source=auto|manual`, `review_status`.

## 9. Alignment strategy — an toàn trước tự động hóa

| Tình huống | Tự động đề xuất | Không được tự làm |
|---|---|---|
| Mỗi từ có pause rõ | Speech region ↔ item theo thứ tự | Không auto-approve nếu thiếu text evidence |
| Nhiều item trên một slide | Candidate lần lượt theo speech turn | Không ép one-to-one nếu một turn đọc nhiều item |
| Câu đọc liên tục | Một region ↔ nguyên câu/cụm | Không chia đều thời lượng thành từng từ |
| Có transcript xác nhận + alignment model đã benchmark | Có thể thử forced alignment | Không mặc định model hỗ trợ Ê Đê |
| Transcript chưa chắc/không có model | Cắt câu/cụm bằng waveform | Không tự tạo word timestamp |
| Giáo viên đọc lại/giải thích | Giữ nhiều candidate có liên hệ cùng item | Không bỏ lần đọc thứ hai |

Candidate lưu: `candidate_id`, `text_item_ids[]`, `speech_region_ids[]`, `suggested_start`, `suggested_end`, `alignment_method`, `confidence`, `evidence_json`, `review_status`. Quan hệ nhiều-nhiều được phép trước khi duyệt.

## 10. Audio outputs

### Original
- Crop từ unprocessed master.
- Không denoise, EQ hoặc normalize.
- Crop theo boundary đã duyệt.
- Khuyến nghị WAV PCM cho bộ phát âm.

### Cleaned
- Optional high-pass/low-cut nếu có rumble và nghe thử thấy cần.
- Denoise plugin như DeepFilterNet nếu noise phù hợp.
- Loudness normalization/peak limiting không gây clipping.
- Export WAV PCM.
- Lưu parameters, pipeline/model version.
- Không tự cắt silence đầu/cuối sau khi user duyệt boundary.

### Synthetic (future)
TTS/voice clone là nhánh riêng, `audio_type=synthetic`; lưu model/voice/version/license. Không thay original và cần người bản ngữ xác minh.

## 11. Failure handling

- OCR unavailable → giữ frame và job partial; hỗ trợ nhập text thủ công.
- VAD unavailable → mở waveform và manual segment được.
- Enhancement fails → original vẫn hoàn tất, cleaned `FAILED`/`NOT_GENERATED`.
- Layout uncertain → `UNKNOWN_LAYOUT`.
- Alignment uncertain → candidate không liên kết; user nối trong UI.
- Corrupt media → fail riêng video đó, batch tiếp tục video khác.
