"""Nạp bảng từ đồng nghĩa tiếng Việt từ data/lexicon/dong_nghia.csv vào bảng vi_synonyms.

Cột của file: nhom, tu, vung, cach_dung (Luôn | Tuỳ câu), nghia_khac, ghi_chu, nguon,
trang_thai (Chờ duyệt | Đúng | Sai), nguoi_duyet.
Mỗi nhóm là các từ cùng một nghĩa; từ đại diện (nhom) cũng là một dòng trong nhóm.
"""
from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import ROOT
from ..core.text import guess_language, nfc, search_key
from ..models import ViSynonym

FILE = ROOT / "data" / "lexicon" / "dong_nghia.csv"
USAGE = {"Luôn": "always", "Tuỳ câu": "depends"}
STATUS = {"Chờ duyệt": "pending", "Đúng": "approved", "Sai": "rejected"}
REGIONS = {"Bắc", "Trung", "Nam", "Tây Nguyên", "chung", "cũ"}


def read_row(number: int, raw: dict) -> dict:
    """Một dòng CSV đã kiểm tra. Sai thì báo số dòng để sửa file."""
    row = {k: nfc(v or "").strip() for k, v in raw.items() if k}

    def need(ok: object, reason: str) -> None:
        if not ok:
            raise ValueError(f"Dòng {number} ({row.get('tu', '')}): {reason}")
    need(all(row.get(c) for c in ("nhom", "tu", "vung", "nguon")), "thiếu nhom, tu, vung hoặc nguon")
    need(guess_language(row["nhom"] + row["tu"]) == "vi", "bảng này chỉ chứa tiếng Việt, không chứa chữ Ê Đê")
    need({r.strip() for r in row["vung"].split(",")} <= REGIONS, f"vung phải nằm trong {', '.join(sorted(REGIONS))}")
    need(row.get("cach_dung") in USAGE, f"cach_dung phải là {' hoặc '.join(USAGE)}")
    need(row["cach_dung"] == "Luôn" or row.get("nghia_khac"), "từ “Tuỳ câu” phải ghi nghia_khac")
    need(row.get("trang_thai") in STATUS, f"trang_thai phải là {', '.join(STATUS)}")
    need(row["trang_thai"] == "Chờ duyệt" or row.get("nguoi_duyet"), "đã duyệt thì phải ghi nguoi_duyet")
    return {"group_name": row["nhom"], "group_key": search_key(row["nhom"]), "word": row["tu"], "word_key": search_key(row["tu"]),
            "region": row["vung"], "usage": USAGE[row["cach_dung"]], "other_meaning": row.get("nghia_khac") or None,
            "note": row.get("ghi_chu") or None, "source": row["nguon"], "status": STATUS[row["trang_thai"]],
            "reviewed_by": row.get("nguoi_duyet") or None}


def read_file(path: Path = FILE) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = [read_row(n, raw) for n, raw in enumerate(csv.DictReader(f), 2)]
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row["group_key"], row["word_key"])
        if key in seen:
            raise ValueError(f"“{row['word']}” bị ghi hai lần trong nhóm “{row['group_name']}”")
        seen.add(key)
    if missing := {r["group_name"] for r in rows if (r["group_key"], r["group_key"]) not in seen}:
        raise ValueError(f"Nhóm chưa có dòng cho từ đại diện: {', '.join(sorted(missing))}")
    return rows


def import_synonyms(db: Session, path: Path = FILE) -> dict:
    """Nạp lại bao nhiêu lần cũng không tạo trùng. Dòng “Chờ duyệt” trong file không xoá kết quả duyệt đã có trong database."""
    report = {"imported": 0, "updated": 0, "unchanged": 0}
    have = {(s.group_key, s.word_key): s for s in db.scalars(select(ViSynonym))}
    for row in read_file(path):
        item = have.get((row["group_key"], row["word_key"]))
        if not item:
            db.add(ViSynonym(**row))
            report["imported"] += 1
            continue
        if row["status"] == "pending":
            row = {k: v for k, v in row.items() if k not in ("status", "reviewed_by")}
        changed = {k: v for k, v in row.items() if getattr(item, k) != v}
        for k, v in changed.items():
            setattr(item, k, v)
        report["updated" if changed else "unchanged"] += 1
    db.flush()
    return report
