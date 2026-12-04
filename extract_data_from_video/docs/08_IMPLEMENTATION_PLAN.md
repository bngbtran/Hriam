# 08 — Implementation Roadmap & Coding Agent Tasks

## 1. Nguyên tắc triển khai

- Xây vertical slice chạy được sớm, không tạo một bộ khung lớn nhưng chưa xử lý được video thật.
- Mỗi phase phải có test và demo.
- Tách adapter cho OCR/VAD/enhancement để thay model không sửa business logic.
- Không bật ASR/forced alignment mặc định.
- Không thêm cloud dependency hoặc API key.
- Dùng sample videos do người dùng cung cấp, không tải video tự động.

## 2. Roadmap

### Phase 0 — Repository foundation

Deliverables:
- Monorepo `backend/`, `frontend/`, `docs/`, `examples/`.
- Python environment lock và Node package lock.
- Config loader, structured logging, project path resolver.
- SQLite migrations.
- Health check endpoint và frontend shell.

Done when: app start local, health endpoint trả OK, project DB được tạo.

### Phase 1 — Input scan + video probe

Tasks:
- Scan folder Input.
- Probe bằng ffprobe.
- SHA-256 duplicate detection.
- Video library UI.
- Job manager + persisted steps/resume cơ bản.

Done when: người dùng scan nhiều file, thấy metadata và lỗi; input không đổi; scan lần hai không nhân đôi.

### Phase 2 — Frame/slide analysis

Tasks:
- Scene cut detector.
- Frame sampling sau transition.
- Visual/OCR hash dedup.
- Timeline slide instances + thumbnail UI.

Done when: với video test, người dùng thấy danh sách slide instance có start/end và xem được frame đại diện.

### Phase 3 — OCR + bilingual candidates

Tasks:
- OCR adapter.
- OCR block schema và geometry.
- Group text lines/columns.
- Layout classes.
- Candidate pairing.
- XLSX/CSV export.
- Text review UI.

Done when: một slide nhiều dòng có thể tạo list text item; item chưa chắc vẫn có trong export; raw OCR không bị overwrite.

### Phase 4 — Audio extraction + waveform

Tasks:
- Extract full audio master.
- Stream API.
- Waveform editor.
- Manual create/adjust segment.
- Sample-accurate crop original.

Done when: user tự kéo boundary trên waveform và export được original WAV có metadata nguồn.

### Phase 5 — VAD + reading style + candidates

Tasks:
- Silero VAD adapter.
- Pause/energy profile.
- Reading style heuristics.
- Alignment candidate generation.
- UI overlay speech region/candidate region.

Done when: hệ thống đề xuất candidate cho 4 kiểu đọc và không tự gọi candidate là word-level truth.

### Phase 6 — Cleaned audio + review workflow

Tasks:
- FFmpeg clean preset.
- Optional DeepFilterNet adapter.
- A/B player.
- Approve/reject/needs review.
- Mark asset stale on boundary change.

Done when: accepted segment có original; cleaned tạo được hoặc có trạng thái failure; regenerate không thay original.

### Phase 7 — Approved dataset export

Tasks:
- Manifest JSONL/CSV/XLSX.
- Package folders.
- Checksum report.
- Export filters and summary.

Done when: export chỉ gồm approved record theo mặc định và có thể truy ngược source.

### Phase 8 — Benchmark hardening

Tasks:
- Build labeled benchmark set.
- Measure OCR/layout/VAD/alignment metrics.
- Tune thresholds.
- Regression tests.
- Installer and offline setup.

Done when: có benchmark report và documented known limitations.

## 3. Task breakdown chi tiết cho coding agent

### BE-001 — Project and configuration layer
- Implement project root resolver.
- Validate all paths under project root.
- Load YAML config with defaults and schema validation.
- Add tests for path traversal, missing directories and invalid config.

### BE-002 — SQLite models/migrations
- Implement entities defined in `05_DATA_MODEL_AND_API.md`.
- Add foreign keys/indexes and transaction boundaries.
- Add migration tests.

### BE-003 — Scanner/probe
- Enumerate supported video files.
- ffprobe wrapper with timeout/error parsing.
- SHA-256 hashing in streaming chunks.
- Idempotent scan.

### BE-004 — Persistent job runner
- Step table and lifecycle.
- Cancellation flag.
- Resume based on input/config/model fingerprints.
- Atomic temp output handling.

### BE-005 — Scene/frame analyzer
- PySceneDetect adapter.
- Sample stable frames.
- Compute pHash/histogram/visual similarity.
- Save scene/frame metadata.

### BE-006 — OCR adapter and layout model
- Define provider interface `detect(image) -> list[OCRBlock]`.
- Implement PaddleOCR adapter.
- Preserve polygon, confidence and raw string.
- Add line grouping, columns, row pairing.

### BE-007 — Candidate spreadsheet exporter
- XLSX/CSV generation.
- Stable headers and UTF-8 handling.
- One candidate per row; include needs-review rows.

### BE-008 — Audio master extraction
- Enumerate and select audio stream.
- FFmpeg extraction to WAV.
- Preserve original master and mono VAD derivative.
- Record all sample rate/channel metadata.

### BE-009 — VAD/pause analyzer
- Silero VAD adapter.
- RMS/energy timeline.
- Speech regions and pause metrics.
- Tunable config and fixture tests.

### BE-010 — Reading style and alignment hypotheses
- Implement rules described in media pipeline.
- Save evidence JSON.
- Never auto-promote low confidence.
- Support text group ↔ speech region many-to-many mapping.

### FE-001 — App shell and project management
- Project selection, scan action, video list, job progress.

### FE-002 — Slide/text candidate review
- Frame preview, text list, pair editor, review state.

### FE-003 — Waveform editor
- WaveSurfer regions/timeline.
- Drag handles, loop, zoom, playhead.
- Keyboard controls and undo/redo.

### FE-004 — A/B audio and review actions
- Original/cleaned players.
- Approve/reject/needs-review.
- Split/merge/link/unlink.

### BE-011 — Crop/export assets
- Validate boundaries.
- Convert seconds to sample indices.
- Original WAV crop.
- Hash and store asset metadata.

### BE-012 — Cleaned audio pipeline
- Configurable filters.
- Optional denoise adapter.
- Loudness/peak validation.
- Asset status and stale logic.

### BE-013 — Dataset export
- Approved-only default.
- JSONL/CSV/XLSX manifests.
- Checksums and export report.

## 4. Coding agent rules

1. Read this entire docs directory before implementation.
2. Implement in phase order; do not skip acceptance criteria.
3. Do not invent test fixtures or claim support for Ê Đê based only on general multilingual marketing claims.
4. No API calls, cloud upload, or telemetry.
5. Keep all thresholds configurable and record them in job metadata.
6. Raw OCR/source media are immutable.
7. No auto-correct or silent translation of Ê Đê.
8. VAD region is not word timestamp.
9. Auto-link candidate is never approved automatically.
10. Any schema/API change must update docs and tests.
11. Add clear logs and graceful error handling.
12. For each phase, provide changed files, tests run, test result, known limitations and manual verification instructions.

## 5. Pull request checklist

- [ ] Acceptance criteria covered.
- [ ] Tests added and pass.
- [ ] No external network call introduced.
- [ ] No input file modified.
- [ ] Paths validated.
- [ ] Provenance preserved.
- [ ] Confidence/uncertainty visible.
- [ ] Docs and example config updated.
