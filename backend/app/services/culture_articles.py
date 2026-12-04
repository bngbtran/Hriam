"""Nhập bài viết về văn hoá Ê Đê trong data/culture/*.md vào trang Văn hoá, ở trạng thái chờ duyệt.

Cách viết một bài: xem data/culture/README.md.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import ROOT
from ..core.ede_alphabet import is_valid_ede
from ..core.text import nfc
from ..models import CulturalItem
from ..models.culture import CULTURE_CATEGORIES

FOLDER = ROOT / "data" / "culture"
AUTHOR = "Nhóm Hriăm biên soạn"
EDE_HEADING, SOURCE_HEADING = "\n## Câu tiếng Ê Đê\n", "\n## Nguồn\n"


def read_article(path: Path) -> dict:
    """Đọc một bài; thiếu phần nào thì báo lỗi kèm tên file."""
    try:
        _, head, text = nfc(path.read_text(encoding="utf-8")).split("---\n", 2)
        meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
        body, rest = text.split(EDE_HEADING)
        quote, refs = rest.split(SOURCE_HEADING)
        ede, meaning, origin = (p.strip() for p in quote.strip().split("\n\n"))
        sources = []
        for line in refs.strip().splitlines():
            title, publisher, *url = (p.strip() for p in line.removeprefix("- ").split(" | "))
            sources.append({"title": title, "publisher": publisher, **({"url": url[0]} if url else {})})
        article = {"slug": path.stem, "title": meta["tieu_de"], "category": meta["danh_muc"], "region": meta["dia_phuong"],
                   "ritual": {"co": True, "khong": False}[meta["nghi_le"]], "summary": meta["tom_tat"],
                   "body": body.strip(), "ede": ede, "meaning": meaning, "origin": origin, "sources": sources}
    except (ValueError, KeyError) as error:
        raise ValueError(f"{path.name}: sai cấu trúc bài viết ({error})") from error
    if article["category"] not in CULTURE_CATEGORIES:
        raise ValueError(f"{path.name}: danh mục lạ {article['category']}")
    if not is_valid_ede(ede):
        raise ValueError(f"{path.name}: câu tiếng Ê Đê có chữ ngoài bảng chữ")
    if any(not s.get("url", "https://").startswith(("https://", "http://")) for s in sources):
        raise ValueError(f"{path.name}: link nguồn không hợp lệ")
    return article


def read_articles(folder: Path = FOLDER) -> list[dict]:
    return [read_article(p) for p in sorted(folder.glob("*.md")) if p.name != "README.md"]


def import_articles(db: Session, folder: Path = FOLDER) -> dict:
    """Bài mới luôn chờ người duyệt. Chạy lại thì cập nhật bài còn chờ, không đụng bài đã duyệt hoặc bị từ chối."""
    report = {"imported": 0, "updated": 0, "kept": 0}
    for a in read_articles(folder):
        ref = f"bai-viet/{a['slug']}"
        item = db.scalar(select(CulturalItem).where(CulturalItem.source_ref == ref, CulturalItem.submitted_by.is_(None)))
        if item and item.status != "pending_review":
            report["kept"] += 1
            continue
        report["updated" if item else "imported"] += 1
        if not item:
            item = CulturalItem(source_ref=ref, status="pending_review", access_tier="public")
            db.add(item)
        item.title, item.category, item.region, item.summary = a["title"], a["category"], a["region"], a["summary"]
        item.storyteller_or_author = AUTHOR
        item.content_ede = a["ede"]
        item.content_vi = f"{a['body']}\n\nCâu tiếng Ê Đê cuối bài có nghĩa: “{a['meaning']}” ({a['origin']})."
        item.sources = a["sources"]
        item.consent_flags = {"can_hoi_ban_ngu": True} if a["ritual"] else {}
        db.flush()
    return report
