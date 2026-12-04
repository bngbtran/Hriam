"""Bài viết văn hoá: đủ bài, đủ nguồn, câu Ê Đê có thật, nhập vào hàng chờ duyệt."""
import csv

import pytest

from app.core.config import ROOT
from app.core.db import SessionLocal
from app.models import CulturalItem
from app.services.culture_articles import import_articles, read_article, read_articles
from app.tests.conftest import make_user

ITEMS = "/api/v1/culture/items"


def run_import() -> dict:
    with SessionLocal() as db:
        report = import_articles(db)
        db.commit()
    return report


def test_articles_meet_the_writing_rules():
    articles = read_articles()
    assert len([a for a in articles if not a["ritual"]]) >= 30
    assert len({a["title"] for a in articles}) == len(articles)
    pairs = set()
    for name in ("tuc_ngu", "su_thi", "ededic"):
        with (ROOT / "data/raw/song_ngu" / f"{name}.tsv").open(encoding="utf-8", newline="") as f:
            pairs |= {(r["ede"], r["vi"]) for r in csv.DictReader(f, delimiter="\t")}
    for a in articles:
        assert 200 <= len(a["body"].split()) <= 500, a["slug"]
        assert any(s.get("url") for s in a["sources"]), a["slug"]
        assert (a["ede"], a["meaning"]) in pairs, a["slug"]


def test_import_waits_for_review_and_keeps_decisions(client):
    total = len(read_articles())
    assert run_import() == {"imported": total, "updated": 0, "kept": 0}
    assert run_import() == {"imported": 0, "updated": total, "kept": 0}

    member, expert = make_user(client, "lan"), make_user(client, "chuyengia", ("language_expert",))
    assert client.get(ITEMS).json()["data"] == []
    assert client.get(ITEMS, headers=member["headers"]).json()["data"] == []
    first = client.get(ITEMS, headers=expert["headers"]).json()
    waiting, cursor = first["data"], first["meta"]["next_cursor"]
    while cursor:
        page = client.get(ITEMS, headers=expert["headers"], params={"cursor": cursor}).json()
        waiting, cursor = waiting + page["data"], page["meta"]["next_cursor"]
    assert len({i["id"] for i in waiting}) == total
    assert any(i["consent_flags"].get("can_hoi_ban_ngu") for i in waiting)

    url = f"{ITEMS}/{waiting[0]['id']}"
    assert client.get(url).status_code == 404
    assert client.get(url, headers=member["headers"]).status_code == 404
    decision = {"approve": True, "decision_note": "Đã đọc và đối chiếu nguồn."}
    assert client.post(f"{url}/review", headers=member["headers"], json=decision).status_code == 403
    assert client.post(f"{url}/review", headers=expert["headers"], json=decision).status_code == 200
    assert client.get(url).json()["data"]["sources"]
    assert run_import() == {"imported": 0, "updated": total - 1, "kept": 1}
    with SessionLocal() as db:
        assert db.query(CulturalItem).count() == total


def test_broken_article_is_reported_by_name(tmp_path):
    path = tmp_path / "thieu-nguon.md"
    path.write_text("---\ntieu_de: A\n---\n\nNội dung\n", encoding="utf-8")
    with pytest.raises(ValueError, match="thieu-nguon.md"):
        read_article(path)
