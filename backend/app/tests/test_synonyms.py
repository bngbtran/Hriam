"""Bảng từ đồng nghĩa tiếng Việt: nạp lại không trùng, không mất kết quả duyệt, không nhận chữ Ê Đê."""
import pytest

from app.core.db import SessionLocal
from app.models import ViSynonym
from app.services.synonyms import import_synonyms, read_file

HEAD = "nhom,tu,vung,cach_dung,nghia_khac,ghi_chu,nguon,trang_thai,nguoi_duyet\n"
PIG = "lợn,lợn,Bắc,Luôn,,,thử,Chờ duyệt,\nlợn,heo,Nam,Luôn,,,thử,Chờ duyệt,\n"


def run(path=None) -> dict:
    with SessionLocal() as db:
        report = import_synonyms(db, path) if path else import_synonyms(db)
        db.commit()
    return report


def test_team_file_loads_twice_without_new_rows(client):
    total = len(read_file())
    assert total >= 99
    assert run() == {"imported": total, "updated": 0, "unchanged": 0}
    assert run() == {"imported": 0, "updated": 0, "unchanged": total}
    with SessionLocal() as db:
        assert db.query(ViSynonym).count() == total
        # một từ ở hai nhóm nghĩa khác nhau
        assert {s.group_name for s in db.query(ViSynonym).filter_by(word_key="ốm")} == {"ốm", "gầy"}


def test_reload_keeps_the_review_and_updates_the_text(client, tmp_path):
    path = tmp_path / "a.csv"
    path.write_text(HEAD + PIG, encoding="utf-8")
    run(path)
    with SessionLocal() as db:
        heo = db.query(ViSynonym).filter_by(word="heo").one()
        heo.status, heo.reviewed_by = "approved", "Lan"
        db.commit()
    path.write_text(HEAD + PIG.replace("heo,Nam", 'heo,"Trung, Nam"'), encoding="utf-8")
    assert run(path) == {"imported": 0, "updated": 1, "unchanged": 1}
    with SessionLocal() as db:
        heo = db.query(ViSynonym).filter_by(word="heo").one()
        assert (heo.region, heo.status, heo.reviewed_by) == ("Trung, Nam", "approved", "Lan")


@pytest.mark.parametrize("line, reason", [
    ("lợn,ŭn,Nam,Luôn,,,thử,Chờ duyệt,", "chỉ chứa tiếng Việt"),
    ("lợn,heo,Miền Nam,Luôn,,,thử,Chờ duyệt,", "vung"),
    ("lợn,heo,Nam,Tuỳ câu,,,thử,Chờ duyệt,", "nghia_khac"),
    ("lợn,heo,Nam,Luôn,,,,Chờ duyệt,", "nguon"),
    ("lợn,heo,Nam,Luôn,,,thử,Đúng,", "nguoi_duyet"),
    ("lợn,Lợn,Nam,Luôn,,,thử,Chờ duyệt,", "hai lần"),
    ("bắp,ngô,Bắc,Luôn,,,thử,Chờ duyệt,", "từ đại diện"),
])
def test_wrong_rows_are_refused_with_a_reason(tmp_path, line, reason):
    path = tmp_path / "a.csv"
    path.write_text(HEAD + PIG.splitlines()[0] + "\n" + line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        read_file(path)
