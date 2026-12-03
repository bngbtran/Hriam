# 05 — Data Model, API và Export Contract

## 1. Quy tắc dữ liệu

- DB giữ metadata và đường dẫn tương đối; audio/video/frame lưu filesystem.
- IDs UUID hoặc ULID bất biến.
- Các timestamp lưu seconds dạng decimal đủ chính xác; khi crop convert sang sample index theo sample rate.
- Giữ raw và corrected text tách biệt.
- Tách speech region tự động khỏi final audio segment do người dùng duyệt.
- Mọi output có `created_by=system|user`, `source_job_id` và review state.

## 2. Entity chính

### `projects`
- `id`, `name`, `root_path`, `config_json`, `created_at`, `updated_at`.

### `videos`
- `id`, `project_id`, `relative_path`, `filename`, `sha256`, `size_bytes`, `duration_seconds`, `width`, `height`, `fps_num`, `fps_den`, `video_codec`, `audio_streams_json`, `status`, `created_at`.

### `jobs`
- `id`, `project_id`, `video_id`, `job_type`, `status`, `progress`, `config_hash`, `error_summary`, `created_at`, `started_at`, `finished_at`.

### `job_steps`
- `id`, `job_id`, `step_name`, `status`, `input_hash`, `config_hash`, `model_name`, `model_version`, `output_manifest_path`, `error_json`, `started_at`, `finished_at`.

### `slide_instances`
- `id`, `video_id`, `start_seconds`, `end_seconds`, `fingerprint`, `representative_frame_path`, `thumbnail_path`, `layout_type`, `layout_confidence`, `detection_method`, `review_status`.

### `ocr_blocks`
- `id`, `slide_instance_id`, `text_raw`, `text_corrected`, `confidence`, `bbox_json`, `polygon_json`, `engine`, `engine_version`, `language_role`, `review_status`.

### `text_items`
- `id`, `slide_instance_id`, `item_order`, `ede_text_raw`, `vi_text_raw`, `ede_text_corrected`, `vi_text_corrected`, `pairing_method`, `pairing_confidence`, `review_status`, `review_note`.

### `reading_style_regions`
- `id`, `video_id`, `start_seconds`, `end_seconds`, `style`, `confidence`, `evidence_json`, `source`, `review_status`.

### `speech_regions`
- `id`, `video_id`, `audio_stream_index`, `start_seconds`, `end_seconds`, `vad_confidence`, `leading_silence_ms`, `trailing_silence_ms`, `source`, `metadata_json`.

### `audio_candidates`
- `id`, `video_id`, `suggested_start`, `suggested_end`, `alignment_method`, `confidence`, `text_item_ids_json`, `speech_region_ids_json`, `evidence_json`, `review_status`.

### `audio_segments`
- `id`, `video_id`, `start_seconds`, `end_seconds`, `segment_level` (`word|phrase|sentence|paragraph|unknown`), `transcript_ede`, `translation_vi`, `text_item_ids_json`, `speaker_label`, `review_status`, `created_by`, `source_candidate_id`, `notes`.

### `audio_assets`
- `id`, `audio_segment_id`, `audio_type` (`original|cleaned|synthetic`), `relative_path`, `sha256`, `format`, `sample_rate`, `channels`, `bit_depth`, `processing_config_json`, `model_name`, `model_version`, `status`, `created_at`.

### `reviews`
- `id`, `target_type`, `target_id`, `action`, `previous_value_json`, `new_value_json`, `reviewer_label`, `created_at`.

## 3. Quan hệ cốt lõi

```mermaid
erDiagram
  PROJECT ||--o{ VIDEO : contains
  VIDEO ||--o{ JOB : processed_by
  JOB ||--o{ JOB_STEP : contains
  VIDEO ||--o{ SLIDE_INSTANCE : has
  SLIDE_INSTANCE ||--o{ OCR_BLOCK : contains
  SLIDE_INSTANCE ||--o{ TEXT_ITEM : proposes
  VIDEO ||--o{ SPEECH_REGION : contains
  VIDEO ||--o{ READING_STYLE_REGION : contains
  VIDEO ||--o{ AUDIO_CANDIDATE : proposes
  VIDEO ||--o{ AUDIO_SEGMENT : contains
  AUDIO_SEGMENT ||--o{ AUDIO_ASSET : has
```

## 4. API conventions

- Base URL: `http://127.0.0.1:<port>/api/v1`.
- JSON request/response; binary audio/frame served through controlled file endpoints.
- Long tasks return `202 Accepted` and `job_id`.
- Errors: `{ "error": {"code":"...", "message":"...", "details":{}} }`.
- Never accept arbitrary filesystem paths from browser; API accepts project-relative IDs/paths validated against project root.

## 5. Endpoint đề xuất

| Method | Endpoint | Mục đích |
|---|---|---|
| POST | `/projects` | Tạo project |
| GET | `/projects` | Liệt kê project |
| GET | `/projects/{id}` | Chi tiết project |
| POST | `/projects/{id}/scan-input` | Quét Input |
| GET | `/projects/{id}/videos` | Danh sách video |
| GET | `/videos/{id}` | Metadata video |
| POST | `/videos/{id}/analyze` | Khởi chạy pipeline, trả job id |
| GET | `/jobs/{id}` | Trạng thái job |
| POST | `/jobs/{id}/cancel` | Hủy job |
| GET | `/videos/{id}/slides` | Slide list |
| GET | `/slides/{id}/frame` | Lấy frame/thumbnail |
| GET | `/videos/{id}/text-items` | Text candidates |
| PATCH | `/text-items/{id}` | Sửa text/review |
| GET | `/videos/{id}/speech-regions` | VAD regions |
| GET | `/videos/{id}/audio-candidates` | Audio candidates |
| PATCH | `/audio-candidates/{id}` | Chỉnh candidate/decision |
| POST | `/audio-segments` | Tạo/duyệt segment thủ công |
| PATCH | `/audio-segments/{id}` | Chỉnh boundary/text/status |
| POST | `/audio-segments/{id}/generate-assets` | Tạo original/cleaned |
| GET | `/audio-segments/{id}/assets` | Liệt kê assets |
| GET | `/audio-assets/{id}/stream` | Stream audio asset |
| GET | `/videos/{id}/audio-master` | Stream audio master |
| POST | `/exports/text-candidates` | Tạo candidates XLSX/CSV |
| POST | `/exports/approved-dataset` | Tạo dataset export |
| GET | `/exports/{id}` | Trạng thái/tải export |

## 6. Ví dụ candidate JSON

```json
{
  "id": "cand_01J...",
  "video_id": "vid_01J...",
  "suggested_start": 32.410,
  "suggested_end": 34.125,
  "segment_level": "phrase",
  "text_item_ids": ["txt_01J..."],
  "speech_region_ids": ["spr_01J..."],
  "alignment_method": "slide_order_plus_vad_pause",
  "confidence": 0.63,
  "review_status": "NEEDS_REVIEW",
  "evidence": {
    "reading_style": "ITEMS_ON_SLIDE",
    "speech_order_index": 2,
    "slide_order_index": 2,
    "pause_before_ms": 510,
    "pause_after_ms": 380
  }
}
```

## 7. Dataset manifest contract

Mỗi segment đã duyệt là một row:

```json
{
  "dataset_record_id": "ede_01J...",
  "project_id": "proj_...",
  "video_id": "vid_...",
  "source": {
    "relative_video_path": "Input/lesson_01.mp4",
    "video_sha256": "...",
    "start_seconds": 32.410,
    "end_seconds": 34.125,
    "slide_instance_id": "slide_..."
  },
  "text": {
    "language": "ede",
    "transcript": "...",
    "translation_language": "vi",
    "translation": "...",
    "segment_level": "phrase"
  },
  "audio": {
    "original": "original/ede_01J...wav",
    "cleaned": "cleaned/ede_01J...wav",
    "synthetic": null
  },
  "review": {
    "status": "APPROVED",
    "reviewed_at": "2026-12-03T10:30:00Z",
    "reviewer_label": "human"
  },
  "provenance": {
    "ocr_engine": "...",
    "vad_engine": "silero-vad",
    "alignment_method": "manual_adjusted_vad_candidate",
    "enhancement_config": {"preset":"speech_clean_v1"}
  }
}
```

## 8. Export directory

```text
Dataset/exports/<export_id>/
├── manifest.jsonl
├── manifest.csv
├── manifest.xlsx
├── original/
├── cleaned/
├── checksums.sha256
└── export_report.json
```

`manifest.jsonl` là format machine-friendly chính. CSV/XLSX dành cho xem và chỉnh sửa bảng; thay đổi ở Excel không được tự động nhập ngược DB nếu không có import-validation workflow riêng.
