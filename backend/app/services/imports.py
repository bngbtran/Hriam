"""Trích dữ liệu từ file bài giảng tải lên: hàng chờ xử lý, duyệt từng mục, xuất dataset.

Phần nặng (OCR, dò giọng) chạy ở scripts/media_import.py trong tiến trình riêng, mỗi lần một file. File không rời khỏi máy chủ.
Không có mục nào tự vào từ điển hay kho giọng đọc: người có quyền duyệt bấm từng mục.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..core.config import ROOT, settings
from ..core.db import SessionLocal, utcnow
from ..core.deps import audit
from ..core.ede_alphabet import is_valid_ede
from ..core.errors import AppError, not_found
from ..core.text import nfc, search_key
from ..models import AudioClip, MediaImport, MediaItem, Suggestion, User
from . import clips, suggestions

log = logging.getLogger("hriam.imports")
SCRIPT = ROOT / "scripts" / "media_import.py"
EXTENSIONS = {"mp4", "mkv", "mov", "webm", "avi", "m4v", "mp3", "wav", "m4a", "ogg", "flac"}
PEAK_HZ = 50  # khớp với scripts/media_import.py
MAX_SPAN = 60.0  # giây nghe hoặc cắt mỗi lần
CLEAN = "highpass=f=70,afftdn=nf=-25,alimiter=limit=0.9:level=disabled"  # bản nghe cho sạch; bản gốc luôn giữ riêng


NEEDS = ("cv2", "paddleocr", "imageio_ffmpeg", "soundfile", "transformers")


def available() -> bool:
    """Máy chủ có đủ thư viện để xử lý không. Bản web gọn nhẹ thường không cài."""
    return SCRIPT.is_file() and all(importlib.util.find_spec(m) for m in NEEDS)


def folder(import_id: uuid.UUID) -> Path:
    return (settings.storage_dir / "imports" / str(import_id)).resolve()


def ffmpeg(*args: str) -> bytes:
    import imageio_ffmpeg
    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", *args], capture_output=True, timeout=120)
    if done.returncode:
        raise AppError(422, "BAD_AUDIO", "Không cắt được đoạn âm thanh này.")
    return done.stdout


# ---------------------------------------------------------------- hàng chờ

class Runner:
    """Một luồng nền, xử lý lần lượt. Tắt máy chủ thì tiến trình con dừng theo; bật lại thì chạy tiếp từ bước đã xong."""

    def __init__(self) -> None:
        self._queue: queue.Queue[uuid.UUID] = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._current: tuple[uuid.UUID, subprocess.Popen] | None = None
        self._stopping = False

    def submit(self, import_id: uuid.UUID) -> None:
        with self._lock:
            if not self._thread:
                self._thread = threading.Thread(target=self._work, name="media-import", daemon=True)
                self._thread.start()
        self._queue.put(import_id)

    def resume(self) -> None:
        """Khi khởi động: đưa lại vào hàng chờ các file đang dở."""
        with SessionLocal() as db:
            db.execute(update(MediaImport).where(MediaImport.status == "running").values(status="queued"))
            db.commit()
            waiting = list(db.scalars(select(MediaImport.id).where(MediaImport.status == "queued")
                                      .order_by(MediaImport.created_at)))
        if waiting and available():
            for import_id in waiting:
                self.submit(import_id)

    def stop(self, import_id: uuid.UUID | None = None) -> None:
        """Dừng file đang chạy. Không truyền import_id: máy chủ đang tắt."""
        if import_id is None:
            self._stopping = True
        with self._lock:
            if self._current and import_id in (None, self._current[0]):
                self._current[1].kill()
                self._current[1].wait(10)

    def _work(self) -> None:
        while True:
            import_id = self._queue.get()
            try:
                self._run(import_id)
            except Exception:
                log.exception("Xử lý file tải lên bị lỗi")
                self._kill()
                try:
                    _set(import_id, "running", status="failed", error="Lỗi khi lưu kết quả.")
                except Exception:  # cơ sở dữ liệu đang lỗi: luồng nền vẫn phải sống để chạy các file sau
                    log.exception("Không ghi được trạng thái lỗi")
            finally:
                self._queue.task_done()

    def _kill(self) -> None:
        with self._lock:
            if self._current:
                self._current[1].kill()
                self._current[1].wait(10)
                self._current = None

    def _run(self, import_id: uuid.UUID) -> None:
        if self._stopping or not _set(import_id, "queued", status="running", step=None, progress=None, error=None):
            return  # đã bị huỷ hoặc xoá trong lúc chờ
        where, message = folder(import_id), None
        flags = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else {}
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
               "HF_HUB_DISABLE_TELEMETRY": "1"}
        with (where / "worker.log").open("wb") as err:
            with self._lock:
                proc = subprocess.Popen([sys.executable, "-W", "ignore", str(SCRIPT), str(where), "--child"], cwd=ROOT, env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, **flags)
                self._current = (import_id, proc)
            if not _set(import_id, "running"):  # bị huỷ ngay trước khi tiến trình kịp chạy
                proc.kill()
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("@@"):
                    continue
                data = json.loads(line[2:])
                message = data.get("error", message)
                if "step" in data:
                    total = data.get("total")
                    _set(import_id, "running", step=data["step"], progress=data["done"] / total if total else None)
            code = proc.wait()
            with self._lock:
                self._current = None
        if self._stopping:
            return  # vẫn để running: lần khởi động sau chạy tiếp
        with SessionLocal() as db:
            if not db.get(MediaImport, import_id):  # bị xoá trong lúc chạy: lúc đó tiến trình con còn giữ file nên chưa xoá hết
                time.sleep(1)
                shutil.rmtree(where, ignore_errors=True)
                return
        if code:
            _set(import_id, "running", status="failed", error=message or "Xử lý bị dừng giữa chừng, có thể do hết bộ nhớ.")
            return
        with SessionLocal() as db:
            row = db.get(MediaImport, import_id, with_for_update=True)
            if row and row.status == "running":
                ingest(db, row, json.loads((where / "result.json").read_text(encoding="utf-8")))
                db.commit()


def _set(import_id: uuid.UUID, when: str, **values) -> bool:
    """Cập nhật khi file còn ở trạng thái `when`. False: người dùng đã huỷ hoặc xoá."""
    with SessionLocal() as db:
        changed = db.execute(update(MediaImport).where(MediaImport.id == import_id, MediaImport.status == when)
                             .values(updated_at=utcnow(), **values)).rowcount
        db.commit()
        return bool(changed)


runner = Runner()


def ingest(db: Session, row: MediaImport, result: dict) -> None:
    """Kết quả của script -> bảng. Mục nào máy nghe thấy thì lấy lần khớp nhất làm mốc đề xuất."""
    row.duration_s, row.has_audio = result["duration"], result["has_audio"]
    row.slides, row.speech, row.versions = result["slides"], result["speech"], result["versions"]
    row.status, row.step, row.progress, row.error = "ready", None, None, None
    for i, item in enumerate(result["items"]):
        best = item["hits"][0] if item["hits"] else {"start": None, "end": None}
        ede, vi = nfc(item["ede"]), nfc(item["vi"])
        db.add(MediaItem(import_id=row.id, position=i, slide=item["slide"], ocr_text=nfc(item["raw"]), ocr_conf=item["conf"],
                         ede_suggested=ede, vi_suggested=vi, ede=ede, vi=vi, pairing=item["pairing"], hits=item["hits"],
                         start_s=best["start"], end_s=best["end"]))


# ---------------------------------------------------------------- tải lên, xem, xoá

class Upload:
    """Nhận file theo từng khúc, không giữ cả file trong RAM."""

    def __init__(self, filename: str):
        self.filename = Path(filename.replace("\\", "/")).name.strip()[:255]
        self.extension = self.filename.rsplit(".", 1)[-1].lower() if "." in self.filename else ""
        if self.extension not in EXTENSIONS:
            raise AppError(415, "BAD_FILE_TYPE", f"Chỉ nhận file video hoặc âm thanh: {', '.join(sorted(EXTENSIONS))}.")
        self.id, self.size, self._hash = uuid.uuid4(), 0, hashlib.sha256()
        self.dir = folder(self.id)
        self.dir.mkdir(parents=True)
        self._file = (self.dir / f"source.{self.extension}").open("wb")

    def write(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if self.size > settings.max_import_mb * 1024 * 1024:
            raise AppError(413, "FILE_TOO_LARGE", f"File tối đa {settings.max_import_mb} MB.")
        self._hash.update(chunk)
        self._file.write(chunk)

    def discard(self) -> None:
        self._file.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def save(self, db: Session, user: User, source: str, license_: str, consent: bool) -> tuple[MediaImport, bool]:
        """(bản ghi, có mới không). File trùng nội dung thì trả bản ghi cũ."""
        self._file.close()
        if not self.size:
            raise AppError(422, "EMPTY_FILE", "File trống.")
        digest = self._hash.hexdigest()
        if old := db.scalar(select(MediaImport).where(MediaImport.sha256 == digest)):
            self.discard()
            return old, False
        row = MediaImport(id=self.id, filename=self.filename, sha256=digest, size_bytes=self.size,
                          source=source.strip()[:500] or None,
                          license=license_.strip()[:120] or None, consent=consent, uploaded_by=user.id)
        db.add(row)
        audit(db, user, "import.create", "media_import", row.id, size=self.size)
        return row, True


def get(db: Session, import_id: uuid.UUID) -> MediaImport:
    row = db.get(MediaImport, import_id)
    if not row:
        raise not_found("Không tìm thấy file này.")
    return row


def view(row: MediaImport, counts: dict[str, int] | None = None) -> dict:
    return {"id": str(row.id), "filename": row.filename, "size_bytes": row.size_bytes, "source": row.source,
            "license": row.license,
            "consent": row.consent, "status": row.status, "step": row.step, "progress": row.progress, "error": row.error,
            "duration_s": row.duration_s, "has_audio": row.has_audio, "created_at": row.created_at, "counts": counts or {}}


def counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    out: dict[uuid.UUID, dict[str, int]] = {}
    for import_id, status, n in db.execute(select(MediaItem.import_id, MediaItem.status, func.count())
                                           .where(MediaItem.import_id.in_(ids)).group_by(MediaItem.import_id, MediaItem.status)):
        out.setdefault(import_id, {})[status] = n
    return out


def item_view(i: MediaItem) -> dict:
    return {"id": str(i.id), "slide": i.slide, "ocr_text": i.ocr_text, "ocr_conf": i.ocr_conf, "pairing": i.pairing,
            "hits": i.hits,
            "ede": i.ede, "vi": i.vi, "start_s": i.start_s, "end_s": i.end_s, "status": i.status,
            "in_voice": i.clip_id is not None, "in_dictionary": i.suggestion_id is not None}


def items(db: Session, import_id: uuid.UUID) -> list[MediaItem]:
    return list(db.scalars(select(MediaItem).where(MediaItem.import_id == import_id).order_by(MediaItem.position)))


def cancel(db: Session, user: User, row: MediaImport) -> None:
    if row.status not in ("queued", "running"):
        raise AppError(409, "NOT_RUNNING", "File này không đang xử lý.")
    row.status = "cancelled"
    audit(db, user, "import.cancel", "media_import", row.id)
    db.commit()
    runner.stop(row.id)


def retry(db: Session, user: User, row: MediaImport) -> None:
    if row.status not in ("failed", "cancelled"):
        raise AppError(409, "NOT_STOPPED", "Chỉ chạy lại được file bị lỗi hoặc đã huỷ.")
    row.status, row.error = "queued", None
    audit(db, user, "import.retry", "media_import", row.id)
    db.commit()
    runner.submit(row.id)


def delete(db: Session, user: User, row: MediaImport) -> None:
    """Xoá file và các mục chưa duyệt. Từ và mẫu giọng đã duyệt nằm ở bảng khác, không mất."""
    audit(db, user, "import.delete", "media_import", row.id, filename=row.filename)
    for item in items(db, row.id):
        db.delete(item)
    db.flush()
    import_id = row.id
    db.delete(row)
    db.commit()
    runner.stop(import_id)
    shutil.rmtree(folder(import_id), ignore_errors=True)


# ---------------------------------------------------------------- sóng âm, nghe thử, ảnh slide

def slide_image(row: MediaImport, index: int) -> Path:
    if not 0 <= index < len(row.slides):
        raise not_found("Không có slide này.")
    path = folder(row.id) / "slides" / Path(row.slides[index]["image"]).name
    if not path.is_file():
        raise not_found("Không tìm thấy ảnh slide.")
    return path


def peaks(row: MediaImport, start: float, end: float) -> list[int]:
    import numpy as np
    path = folder(row.id) / "peaks.npy"
    if not path.is_file():
        raise not_found("File này không có âm thanh.")
    data = np.load(path, mmap_mode="r")
    return data[int(max(0.0, start) * PEAK_HZ):int(max(0.0, end) * PEAK_HZ)].tolist()


def _check_span(row: MediaImport, start: float, end: float) -> None:
    if not (0 <= start < end <= (row.duration_s or 0) + 0.5):
        raise AppError(422, "BAD_SPAN", "Mốc đầu phải trước mốc cuối và nằm trong file.")
    if not 0.1 <= end - start <= MAX_SPAN:
        raise AppError(422, "BAD_SPAN", f"Đoạn phải dài từ 0,1 đến {MAX_SPAN:.0f} giây.")


def cut(row: MediaImport, start: float, end: float, cleaned: bool = False) -> bytes:
    """WAV của đoạn này, cắt từ âm thanh gốc, giữ tần số và số kênh. cleaned: bản đã lọc ồn."""
    _check_span(row, start, end)
    master = folder(row.id) / "master.wav"
    if not master.is_file():
        raise not_found("File này không có âm thanh.")
    with tempfile.TemporaryDirectory() as tmp:  # ghi ra file để phần đầu WAV có độ dài đúng
        out = Path(tmp) / "cut.wav"
        ffmpeg("-ss", f"{start:.3f}", "-i", str(master), "-t", f"{end - start:.3f}", *(["-af", CLEAN] if cleaned else []),
               "-c:a", "pcm_s16le", str(out))
        return out.read_bytes()


# ---------------------------------------------------------------- duyệt

def get_item(db: Session, import_id: uuid.UUID, item_id: uuid.UUID) -> MediaItem:
    item = db.get(MediaItem, item_id, with_for_update=True)
    if not item or item.import_id != import_id:
        raise not_found("Không tìm thấy mục này.")
    return item


def add_item(db: Session, row: MediaImport, slide: int | None) -> MediaItem:
    """Mục trống để người duyệt tự gõ chữ và chọn đoạn."""
    if row.status != "ready":
        raise AppError(409, "NOT_READY", "File chưa xử lý xong.")
    if slide is not None and not 0 <= slide < len(row.slides):
        raise not_found("Không có slide này.")
    last = db.scalar(select(func.max(MediaItem.position)).where(MediaItem.import_id == row.id))
    item = MediaItem(import_id=row.id, position=0 if last is None else last + 1, slide=slide, pairing="manual", hits=[])
    db.add(item)
    db.flush()
    return item


def edit(db: Session, row: MediaImport, item: MediaItem, ede: str, vi: str, start: float | None, end: float | None) -> None:
    if item.status != "pending":
        raise AppError(409, "ALREADY_REVIEWED", "Mục này đã được duyệt.")
    if (start is None) != (end is None):
        raise AppError(422, "BAD_SPAN", "Cần cả mốc đầu và mốc cuối.")
    if start is not None:
        _check_span(row, start, end)
    item.ede, item.vi, item.start_s, item.end_s = nfc(ede).strip(), nfc(vi).strip(), start, end


def _save_voice(db: Session, user: User, row: MediaImport, item: MediaItem) -> None:
    """Đoạn đã duyệt vào kho mẫu giọng: 16 kHz mono như các mẫu đang có, không lọc ồn."""
    path = clips.AUDIO_ROOT / "tts" / "clips" / "imports" / str(row.id) / f"{item.id}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    _check_span(row, item.start_s, item.end_s)
    ffmpeg("-ss", f"{item.start_s:.3f}", "-i", str(folder(row.id) / "master.wav"), "-t", f"{item.end_s - item.start_s:.3f}",
           "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(path))
    best = next((h["score"] for h in item.hits if h["start"] < item.end_s and h["end"] > item.start_s), None)
    same = not item.ede_suggested or item.ede_suggested == item.ede
    clip = AudioClip(path=path.relative_to(clips.AUDIO_ROOT.parent.parent).as_posix(),
                     text_suggested=item.ede_suggested or item.ede,
                     text_vi=item.vi or None, start_s=item.start_s, end_s=item.end_s, source_video=row.source or row.filename,
                     license=row.license, consent=row.consent, aligned_score=best)
    db.add(clip)
    db.flush()
    clips.review(db, user, clip.id, "correct" if same else "corrected", None if same else item.ede)
    item.clip_id = clip.id


def _save_text(db: Session, user: User, row: MediaImport, item: MediaItem) -> None:
    if any(search_key(f["text"]) == search_key(item.ede) for f in suggestions.approved_forms(db, item.vi)):
        return  # từ điển đã có đúng cặp này
    start = row.slides[item.slide]["start"] if item.slide is not None else item.start_s or 0
    at = f"{int(start) // 60}:{int(start) % 60:02d}"
    s = db.scalar(select(Suggestion).where(Suggestion.vi_word == item.vi, Suggestion.candidate_ede == item.ede,
                                           Suggestion.status == "pending"))
    if not s:
        s = Suggestion(vi_word=item.vi, candidate_ede=item.ede, source_url=f"{row.source or row.filename} ({at})",
                       license=row.license)
        db.add(s)
        db.flush()
    suggestions.review(db, user, s.id, "correct", None)
    item.suggestion_id = s.id


def decide(db: Session, user: User, row: MediaImport, item: MediaItem, action: str, text: bool, voice: bool) -> None:
    """approve: đưa vào từ điển (text) và kho giọng đọc (voice). reject: bỏ. reopen: mở lại mục đã bỏ."""
    if action == "reopen":
        if item.status != "rejected":
            raise AppError(409, "NOT_REJECTED", "Chỉ mở lại được mục đã bỏ.")
        item.status, item.reviewed_by, item.reviewed_at = "pending", None, None
        return
    if item.status != "pending":
        raise AppError(409, "ALREADY_REVIEWED", "Mục này đã được duyệt.")
    if action == "approve":
        if not is_valid_ede(item.ede):
            raise AppError(422, "INVALID_EDE", "Chữ Ê Đê phải viết bằng bảng chữ Ê Đê (số viết thành chữ).")
        if not text and not voice:
            raise AppError(422, "NOTHING_TO_SAVE", "Chọn ít nhất một nơi để lưu: từ điển hoặc giọng đọc.")
        if text and not item.vi:
            raise AppError(422, "MISSING_MEANING", "Cần nghĩa tiếng Việt để lưu vào từ điển.")
        if voice and item.start_s is None:
            raise AppError(422, "MISSING_SPAN", "Cần chọn đoạn âm thanh để lưu giọng đọc.")
        if text:
            _save_text(db, user, row, item)
        if voice:
            _save_voice(db, user, row, item)
    item.status = "approved" if action == "approve" else "rejected"
    item.reviewed_by, item.reviewed_at = user.id, utcnow()
    audit(db, user, f"import_item.{action}", "media_item", item.id)


# ---------------------------------------------------------------- xuất

COLUMNS = ["id", "status", "slide", "slide_start", "ocr_text", "ocr_conf", "pairing", "ede_suggested", "vi_suggested", "ede",
           "vi",
           "start_s", "end_s", "filename", "file_sha256", "source", "license", "consent"]


def _record(row: MediaImport, i: MediaItem) -> dict:
    return {"id": str(i.id), "status": i.status, "slide": i.slide,
            "slide_start": row.slides[i.slide]["start"] if i.slide is not None else None,
            "ocr_text": i.ocr_text, "ocr_conf": i.ocr_conf, "pairing": i.pairing, "ede_suggested": i.ede_suggested,
            "vi_suggested": i.vi_suggested, "ede": i.ede, "vi": i.vi, "start_s": i.start_s, "end_s": i.end_s,
            "filename": row.filename,
            "file_sha256": row.sha256, "source": row.source, "license": row.license, "consent": row.consent}


def _csv(records: list[dict]) -> bytes:
    """Có BOM để Excel đọc đúng dấu. Ô bắt đầu bằng = + - @ được thêm dấu nháy để Excel không chạy như công thức."""
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    for r in records:
        writer.writerow({k: f"'{v}" if isinstance(v, str) and v[:1] in "=+-@\t\r" and v else v for k, v in r.items()})
    return out.getvalue().encode("utf-8-sig")


def export_csv(db: Session, row: MediaImport) -> bytes:
    return _csv([_record(row, i) for i in items(db, row.id)])


def export_zip(db: Session, row: MediaImport) -> Path:
    """Chỉ mục đã duyệt: manifest, âm thanh gốc, bản lọc ồn và mã kiểm. Người gọi xoá file sau khi gửi."""
    approved = [i for i in items(db, row.id) if i.status == "approved"]
    if not approved:
        raise AppError(409, "NOTHING_APPROVED", "Chưa có mục nào được duyệt để xuất.")
    fd, name = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    path, sums, records = Path(name), [], []
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            def put(where: str, data: bytes) -> str:
                z.writestr(where, data)
                sums.append(f"{hashlib.sha256(data).hexdigest()}  {where}")
                return where
            for i in approved:
                r = _record(row, i) | {"audio_original": None, "audio_cleaned": None, "pipeline": row.versions}
                if i.clip_id and i.start_s is not None:
                    r["audio_original"] = put(f"original/{i.id}.wav", cut(row, i.start_s, i.end_s))
                    r["audio_cleaned"] = put(f"cleaned/{i.id}.wav", cut(row, i.start_s, i.end_s, cleaned=True))
                records.append(r)
            put("manifest.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode())
            put("manifest.csv", _csv(records))
            z.writestr("checksums.sha256", "\n".join(sums) + "\n")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path
