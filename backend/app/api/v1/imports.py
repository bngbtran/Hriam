"""Quản trị: tải file bài giảng lên, theo dõi xử lý, duyệt chữ và đoạn đọc trích được."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from ...core.config import settings
from ...core.db import get_db
from ...core.deps import require
from ...core.errors import AppError, ok
from ...models import MediaImport, User
from ...schemas.requests import ImportItemDecisionIn, ImportItemIn, ImportItemNewIn
from ...services import imports

router = APIRouter(prefix="/admin/imports", tags=["admin-imports"])
can_view, can_decide = require("lexicon.review"), require("lexicon.approve")


@router.get("")
def list_imports(_: User = Depends(can_view), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(MediaImport).order_by(MediaImport.created_at.desc()).limit(100)))
    counts = imports.counts(db, [r.id for r in rows])
    return ok([imports.view(r, counts.get(r.id)) for r in rows],
              extra_meta={"available": imports.available(), "max_mb": settings.max_import_mb,
                          "extensions": sorted(imports.EXTENSIONS)})


@router.post("")
async def upload(request: Request, filename: str = Query(min_length=1, max_length=300), source: str = Query("", max_length=500),
                 license: str = Query("", max_length=120), consent: bool = False, user: User = Depends(can_decide),
                 db: Session = Depends(get_db)):
    """Thân request là nội dung file. Trả 202: xử lý ở nền, hỏi lại bằng GET /admin/imports/{id}."""
    if not imports.available():
        raise AppError(503, "IMPORT_UNAVAILABLE", "Máy chủ này chưa cài phần xử lý video (phần 3 trong requirements.txt).")
    if int(request.headers.get("content-length") or 0) > settings.max_import_mb * 1024 * 1024:
        raise AppError(413, "FILE_TOO_LARGE", f"File tối đa {settings.max_import_mb} MB.")
    file = imports.Upload(filename)
    try:
        async for chunk in request.stream():
            await run_in_threadpool(file.write, chunk)
        row, new = await run_in_threadpool(file.save, db, user, source, license, consent)
        await run_in_threadpool(db.commit)
    except BaseException:
        file.discard()
        raise
    if new:
        imports.runner.submit(row.id)
    return ok({**imports.view(row), "duplicate": not new}, 202 if new else 200)


@router.get("/{import_id}")
def detail(import_id: uuid.UUID, _: User = Depends(can_view), db: Session = Depends(get_db)):
    row = imports.get(db, import_id)
    return ok({**imports.view(row, imports.counts(db, [row.id]).get(row.id)), "slides": row.slides, "speech": row.speech,
               "items": [imports.item_view(i) for i in imports.items(db, row.id)]})


@router.post("/{import_id}/cancel")
def cancel(import_id: uuid.UUID, user: User = Depends(can_decide), db: Session = Depends(get_db)):
    row = imports.get(db, import_id)
    imports.cancel(db, user, row)
    return ok(imports.view(row))


@router.post("/{import_id}/retry")
def retry(import_id: uuid.UUID, user: User = Depends(can_decide), db: Session = Depends(get_db)):
    row = imports.get(db, import_id)
    imports.retry(db, user, row)
    return ok(imports.view(row))


@router.delete("/{import_id}")
def delete(import_id: uuid.UUID, user: User = Depends(can_decide), db: Session = Depends(get_db)):
    imports.delete(db, user, imports.get(db, import_id))
    return ok({"deleted": True})


@router.get("/{import_id}/slides/{index}", response_class=FileResponse)
def slide(import_id: uuid.UUID, index: int, _: User = Depends(can_view), db: Session = Depends(get_db)):
    return FileResponse(imports.slide_image(imports.get(db, import_id), index), media_type="image/jpeg")


@router.get("/{import_id}/peaks")
def peaks(import_id: uuid.UUID, start: float, end: float, _: User = Depends(can_view), db: Session = Depends(get_db)):
    return ok(imports.peaks(imports.get(db, import_id), start, end), extra_meta={"per_second": imports.PEAK_HZ})


@router.get("/{import_id}/audio")
def audio(import_id: uuid.UUID, start: float, end: float, cleaned: bool = False, _: User = Depends(can_view),
          db: Session = Depends(get_db)):
    return Response(imports.cut(imports.get(db, import_id), start, end, cleaned), media_type="audio/wav")


@router.post("/{import_id}/items")
def add_item(import_id: uuid.UUID, body: ImportItemNewIn, _: User = Depends(can_decide), db: Session = Depends(get_db)):
    item = imports.add_item(db, imports.get(db, import_id), body.slide)
    db.commit()
    return ok(imports.item_view(item), 201)


@router.put("/{import_id}/items/{item_id}")
def edit_item(import_id: uuid.UUID, item_id: uuid.UUID, body: ImportItemIn, _: User = Depends(can_decide),
              db: Session = Depends(get_db)):
    item = imports.get_item(db, import_id, item_id)
    imports.edit(db, imports.get(db, import_id), item, body.ede, body.vi, body.start_s, body.end_s)
    db.commit()
    return ok(imports.item_view(item))


@router.post("/{import_id}/items/{item_id}")
def decide_item(import_id: uuid.UUID, item_id: uuid.UUID, body: ImportItemDecisionIn, user: User = Depends(can_decide),
                db: Session = Depends(get_db)):
    """Duyệt, bỏ hoặc mở lại. `edit` (nếu có) được lưu trước, trong cùng giao dịch."""
    row, item = imports.get(db, import_id), imports.get_item(db, import_id, item_id)
    if body.edit and body.action != "reopen":
        imports.edit(db, row, item, body.edit.ede, body.edit.vi, body.edit.start_s, body.edit.end_s)
    imports.decide(db, user, row, item, body.action, body.save_text, body.save_voice)
    db.commit()
    return ok(imports.item_view(item))


@router.get("/{import_id}/export.csv")
def export_csv(import_id: uuid.UUID, _: User = Depends(can_view), db: Session = Depends(get_db)):
    """Mọi mục, kể cả chưa duyệt; cột status cho biết trạng thái."""
    return Response(imports.export_csv(db, imports.get(db, import_id)), media_type="text/csv; charset=utf-8")


@router.get("/{import_id}/export.zip", response_class=FileResponse)
def export_zip(import_id: uuid.UUID, _: User = Depends(can_view), db: Session = Depends(get_db)):
    path = imports.export_zip(db, imports.get(db, import_id))
    return FileResponse(path, media_type="application/zip", background=BackgroundTask(path.unlink, missing_ok=True))
