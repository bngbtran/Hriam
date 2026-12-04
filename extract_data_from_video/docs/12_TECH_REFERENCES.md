# 12 — Technical References and Model Selection Notes

Các tài liệu được rà soát ngày **2026-12-03**. Đây là nguồn tham khảo để coding agent kiểm tra lại phiên bản trước khi pin dependencies; không có nghĩa model đã được benchmark trên tiếng Ê Đê.

## Media processing

- [FFmpeg Documentation](https://www.ffmpeg.org/documentation.html) — tham khảo `ffmpeg`, `ffprobe`, filters, codecs, muxers/demuxers.
- [PySceneDetect documentation](https://www.scenedetect.com/docs/latest/) — scene detection, scene list, frame export và video splitting. Trang docs hiện hiển thị bản 0.7.3; project GitHub ghi release 0.7.3 ngày 2026-11-08. License repo: BSD-3-Clause.

## OCR

- [PaddleOCR Documentation](https://www.paddleocr.ai/main/en/index.html) — các phiên bản OCR và đa ngôn ngữ. Tài liệu hiện mô tả PP-OCRv6 với hỗ trợ 50 ngôn ngữ, trong đó có các ngôn ngữ Latin như Vietnamese; PaddleOCR-VL mô tả hỗ trợ 109 ngôn ngữ ở tài liệu tương ứng.
- **Quan trọng:** danh sách ngôn ngữ Latin hoặc Vietnamese không chứng minh độ chính xác với chính tả Ê Đê. Phải benchmark bằng ảnh slide thực tế và giữ manual correction.
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) có thể được đánh giá như baseline/alternative. Kiểm tra traineddata tương ứng và license từng model trước khi phân phối.

## Voice activity detection

- [Silero VAD GitHub](https://github.com/snakers4/silero-vad) — VAD local; repo công bố MIT license, hỗ trợ trả speech timestamps và tùy chỉnh threshold/min speech/min silence/padding. Đây là bộ phát hiện vùng lời nói, không phải ASR hoặc word-level aligner.

## ASR / forced alignment (optional only)

- [OpenAI Whisper GitHub](https://github.com/openai/whisper) — multilingual speech recognition. Phải kiểm tra danh sách language/tokenizer hiện tại và đánh giá riêng tiếng Ê Đê; không giả định hỗ trợ chất lượng tốt.
- [WhisperX GitHub](https://github.com/m-bain/whisperX) — word-level timestamps/diarization workflow; README nói alignment model phụ thuộc ngôn ngữ. Nếu language không có alignment model mặc định, cần tìm phoneme-based ASR model phù hợp và test trên dữ liệu. Vì vậy không bật trong MVP trước khi có benchmark.

## Audio enhancement

- [DeepFilterNet GitHub](https://github.com/Rikorose/DeepFilterNet) — speech enhancement/noise suppression. Repo nêu code dual-licensed MIT hoặc Apache-2.0. Cần xác minh license riêng của model weights/dependencies trước khi đóng gói.
- Dùng FFmpeg filters làm baseline đơn giản trước khi thêm model denoising. Luôn A/B nghe và giữ original.

## Waveform UI

- [wavesurfer.js documentation](https://wavesurfer.pages.dev/docs/) — waveform renderer và plugin ecosystem.
- [Regions plugin](https://wavesurfer.pages.dev/docs/plugins/regions/) — region overlay có thể kéo, resize, click và play riêng; phù hợp yêu cầu chọn/cắt audio bằng chuột.

## Implementation note

Coding agent phải pin version cụ thể trong lock files sau khi test tương thích Python/Node/OS. Không dùng `latest` trong production lock; ghi lại version, license và checksum của model assets. Kiểm tra riêng license của code, pretrained weights và dữ liệu huấn luyện của từng model.
