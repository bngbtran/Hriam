# 06 — Review Studio UI Specification

## 1. Mục tiêu UX

Giao diện phải giúp người dùng chọn/chỉnh audio trực tiếp trên waveform. Nhập timestamp bằng tay chỉ là thao tác phụ cho trường hợp cần độ chính xác đặc biệt.

## 2. Layout đề xuất

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Video: lesson_01.mp4      Job: Completed with review items     [Export]  │
├───────────────────┬──────────────────────────────────────────────────────┤
│ Candidate queue   │ Video / Slide preview                                │
│                   │ ┌──────────────────────────────────────────────────┐ │
│ [ ] #001 00:32    │ │             slide frame at playhead                │ │
│ [ ] #002 00:38    │ └──────────────────────────────────────────────────┘ │
│ [ ] #003 00:51    │ Reading style: ITEMS_ON_SLIDE   Confidence: 0.72       │
│                   ├──────────────────────────────────────────────────────┤
│ Filter: Needs     │ Waveform                                             │
│ review / Accepted│  00:30       |---- selected audio region ----| 00:40 │
│                   │  [play] [loop] [zoom -] [zoom +] [reset]              │
│                   ├──────────────────────────────────────────────────────┤
│ Text pair         │ Ê Đê text:      [................................]   │
│ Slide row 2       │ Vietnamese:     [................................]   │
│                   │ Audio: [Original ▶] [Cleaned ▶] [Create cleaned]       │
│                   │ [Split] [Merge] [Reject] [Needs review] [Approve]     │
└───────────────────┴──────────────────────────────────────────────────────┘
```

## 3. Components

### A. Candidate queue

- List theo thời gian.
- Filter: `NEEDS_REVIEW`, `APPROVED`, `REJECTED`, `UNLINKED`, `LOW_CONFIDENCE`.
- Mỗi item hiển thị video time range, text preview, style và confidence.
- Sort theo timestamp hoặc confidence thấp trước.
- Không ẩn candidate rejected; có thể lọc.

### B. Video/frame preview

- Hiển thị frame tại playhead hoặc representative slide.
- Scrub playhead đồng bộ video time và waveform time.
- Có next/previous slide.
- Cho phép mở frame original ở kích thước lớn.

### C. Text pair editor

- Các field Ê Đê và tiếng Việt editable.
- Hiển thị OCR raw và user correction riêng.
- Hiển thị OCR confidence, bbox và language-role suggestion.
- Nút `Mark text verified`.
- Trường hợp nhiều row: hiển thị danh sách row và hỗ trợ chọn row hiện tại.

### D. Waveform editor

Dùng wavesurfer.js với Regions + Timeline plugin hoặc thư viện tương đương.

Bắt buộc:
- Vẽ waveform/timeline.
- Play/pause, click-to-seek.
- Region có start/end draggable và resizable.
- Loop region.
- Zoom in/out, pan.
- Hiển thị current time và duration.
- Undo/redo boundary changes.
- Keyboard shortcuts: Space play/pause, `[` set start, `]` set end, `J/L` step/seek, `Z` zoom selection (phím có thể đổi trong Settings).
- Tôn trọng sample precision khi lưu boundary; UI có thể hiển thị milliseconds.

### E. Audio A/B panel

- Nút nghe Original và Cleaned.
- A/B cùng timestamp/boundary.
- Không autoplay khi user mở record.
- Hiển thị asset path nội bộ, waveform hoặc duration và trạng thái generation.
- Cho phép regenerate cleaned theo preset khác mà không đổi original.

### F. Review actions

- `Approve`: chỉ bật khi transcript và boundary ở trạng thái hợp lệ theo policy.
- `Needs review`: lưu lý do và không export ở gói approved.
- `Reject`: giữ lại record và lý do; không xóa file nguồn.
- `Split`: chia một segment thành hai; tạo ID mới cho cả hai hoặc giữ ID cho segment đầu theo policy, phải có audit history.
- `Merge`: gộp các segment liền kề; không xóa audit history.
- `Unlink`: bỏ liên kết text/audio nhưng giữ cả hai nguồn.

## 4. Hành vi khi user chỉnh waveform

1. Khi kéo start/end, frontend chỉ cập nhật preview state.
2. Debounce autosave hoặc chỉ gọi save khi user nhấn Apply; policy phải nhất quán.
3. Backend validate `0 <= start < end <= duration`.
4. Boundary được lưu với precision đủ để quy đổi thành sample index.
5. Nếu user thay đổi boundary sau khi đã tạo asset, mark các asset cũ `STALE` và yêu cầu regenerate.
6. Lưu audit event: previous boundary, new boundary, thời gian sửa.

## 5. Empty/error states

- Không có audio: panel nêu rõ lý do, vẫn cho duyệt OCR.
- Không có VAD candidate: cho user tạo region từ waveform.
- Không có OCR: cho nhập text thủ công.
- Cleaned failed: vẫn giữ original và cho export nếu user chấp nhận.
- Audio file không load được: báo API/storage error, không hiện waveform giả.

## 6. Accessibility và performance

- Tất cả thao tác chính có keyboard alternative.
- Focus ring và label rõ ràng.
- Không chỉ dùng màu để biểu diễn trạng thái.
- Waveform không render toàn file cực dài một lần nếu gây lag; dùng peaks/cache/chunking.
- Giải phóng WaveSurfer instance khi đổi segment/unmount để tránh memory leak.
- Dùng request cancellation khi user chuyển candidate nhanh.

## 7. Trạng thái UI

`loading`, `ready`, `dirty`, `saving`, `generating_original`, `generating_cleaned`, `approved`, `rejected`, `error`.

Không cho user approve khi đang có thay đổi chưa lưu hoặc asset boundary đã stale mà workflow yêu cầu regenerate.
