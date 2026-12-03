# 03 — System Architecture

## 1. Kiến trúc đề xuất

Chọn **modular monolith local-first** thay vì microservices. Ứng dụng chạy trên một máy; chưa cần Redis/queue server hoặc triển khai phân tán.

```mermaid
flowchart TD
  U[User] --> FE[React + TypeScript Review UI]
  FE --> API[FastAPI localhost]
  API --> DB[(SQLite metadata)]
  API --> JM[Job Manager]
  JM --> VP[Video Pipeline]
  JM --> AP[Audio Pipeline]
  VP --> SD[Scene & Slide Detection]
  SD --> OCR[OCR + Layout Pairing]
  AP --> VAD[VAD + Pause Analysis]
  OCR --> C[Candidate Store]
  VAD --> C
  C --> DB
  VP --> FS[(Local Workspace / Dataset)]
  AP --> FS
```

## 2. Stack khuyến nghị

| Layer | Công nghệ | Vai trò |
|---|---|---|
| Backend | Python 3.11+ hoặc bản tương thích ML dependencies đã khóa | Pipeline, API, jobs |
| API | FastAPI + Pydantic | REST API local |
| DB | SQLite + SQLAlchemy + Alembic | Metadata, jobs, review state |
| Video | FFmpeg/ffprobe, OpenCV, PySceneDetect | Decode, metadata, scene/frame analysis |
| OCR | PaddleOCR thử nghiệm trước; Tesseract làm baseline/alternative | Text detection/recognition |
| VAD | Silero VAD | Speech activity timestamps |
| Enhancement | FFmpeg filters trước; DeepFilterNet optional | Cleaned audio |
| Frontend | React + TypeScript + Vite | Review UI |
| Waveform | wavesurfer.js Regions + Timeline plugins | Waveform, chỉnh vùng |
| Export | pandas + openpyxl + csv/json | XLSX/CSV/JSONL |
| Test | pytest, Vitest, Playwright | Unit/integration/UI |

### Lưu ý chọn model

- PaddleOCR hỗ trợ nhiều ngôn ngữ Latin gồm tiếng Việt, phù hợp làm baseline cho slide song ngữ. Tuy nhiên điều đó **không chứng minh** OCR chính xác toàn bộ quy ước chính tả Ê Đê, ký tự đặc thù hoặc font video. Cần benchmark trên slide thực tế.
- Whisper/WhisperX có thể được thử như plugin tùy chọn, không phải dependency lõi. Word-level alignment cần model phù hợp ngôn ngữ; không giả định có sẵn model tốt cho Ê Đê.
- Silero VAD phát hiện vùng lời nói, không xác định từ nào đang được nói.

## 3. Ranh giới module backend

```text
backend/app/
├── main.py
├── api/
│   ├── routes_projects.py
│   ├── routes_videos.py
│   ├── routes_jobs.py
│   ├── routes_candidates.py
│   ├── routes_audio.py
│   └── routes_exports.py
├── core/                 # config, paths, logging, errors
├── db/                   # models, session, migrations
├── services/             # project, scanner, job, candidate, review, export
├── pipeline/
│   ├── orchestrator.py
│   ├── video_probe.py
│   ├── scene_detection.py
│   ├── frame_sampler.py
│   ├── slide_dedup.py
│   ├── ocr_engine.py
│   ├── layout_analyzer.py
│   ├── bilingual_pairing.py
│   ├── audio_extract.py
│   ├── vad.py
│   ├── pause_analysis.py
│   ├── reading_style.py
│   ├── alignment_candidates.py
│   ├── audio_crop.py
│   ├── audio_clean.py
│   └── exporters.py
├── adapters/
│   ├── ocr/
│   ├── vad/
│   ├── asr/               # optional, disabled by default
│   └── enhancement/
└── schemas/
```

Frontend dự kiến:

```text
frontend/src/
├── app/  ├── api/  ├── pages/
│   ├── ProjectPage.tsx
│   ├── VideoLibraryPage.tsx
│   ├── ProcessingJobsPage.tsx
│   ├── CandidateReviewPage.tsx
│   └── DatasetExportPage.tsx
├── components/
│   ├── WaveformEditor/
│   ├── VideoFramePreview/
│   ├── TextPairEditor/
│   ├── CandidateList/
│   ├── AudioABPlayer/
│   └── ReviewActions/
├── hooks/  ├── types/  └── tests/
```

## 4. Data flow

1. Scanner tạo `video` record từ `Input/`.
2. Job orchestrator tạo pipeline steps theo input/config hash.
3. Video pipeline trích frame và phát hiện slide instance.
4. OCR pipeline tạo blocks và slide classification.
5. Pairing tạo bilingual text candidates có geometry evidence.
6. Audio pipeline extract master, chạy VAD và pause analysis.
7. Alignment candidate generator kết hợp slide timeline, reading style và speech regions.
8. Candidate store lưu kết quả; exporter tạo candidates XLSX/CSV.
9. Review UI cho user sửa text và timestamp.
10. Khi approve, cropper tạo original; cleaner tạo cleaned.
11. Dataset exporter tạo manifest và package các record đã duyệt.

## 5. Job orchestration và tái lập

Các step độc lập:

`probe_video` → `detect_scenes` → `sample_frames` → `deduplicate_slides` → `run_ocr` → `classify_layout` → `pair_bilingual_text` → `extract_audio` → `run_vad` → `detect_pauses` → `generate_audio_candidates` → `export_text_candidates`.

Mỗi step lưu status, input hash, config hash, model/version, output manifest, started/finished time và error. Khi rerun chỉ reuse output khi input hash, config hash và model version trùng. Đổi OCR config thì invalidate OCR/layout/pairing và downstream, không cần extract video lại.

## 6. Local privacy and security

- API mặc định bind `127.0.0.1`; CORS chỉ cho frontend local origin.
- Validate mọi relative path, chặn `../` và không cho API mở arbitrary file.
- Log hạn chế ghi path tuyệt đối và transcript thô.
- Không telemetry, crash upload hoặc external assets.
- LAN access chỉ mở bằng explicit config và cảnh báo.

## 7. Storage

Filesystem chứa media/intermediate; SQLite chứa relational metadata. Đường dẫn trong DB tương đối project root để project có thể di chuyển. Ghi file vào `.tmp`, kiểm tra hoàn tất, rồi atomic rename. Backup DB và manifest cùng media đã duyệt.

## 8. Scaling sau MVP

Chỉ khi benchmark cho thấy bottleneck mới tách worker hoặc thêm Redis/Celery/RQ. Không đưa các thành phần này vào MVP nếu một process/job manager local đáp ứng được.
