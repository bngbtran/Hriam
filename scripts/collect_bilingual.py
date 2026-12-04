#!/usr/bin/env python3
"""Gom câu song ngữ Ê Đê – Việt từ nhiều nguồn vào data/raw/song_ngu/song_ngu.tsv.

    python scripts/collect_bilingual.py          # cần mạng: tải từ Hugging Face và Wiktionary
    python scripts/collect_bilingual.py --force  # ghi đè cả khi file đã có người duyệt

Nguồn (xem docs/data_sources.csv):
  - Các file đã chép sẵn trong data/raw/song_ngu (xem TABLES): sử thi, tục ngữ, giáo trình cũ, từ điển ededic.
  - Ama Sakin: chữ trên slide video, đọc bằng mắt và chép vào ama_sakin_chep_tay.tsv.
  - YPHIC/rhade_ttt_model_v01: chỉ lấy các dòng có mã trong yphic_giu.txt.
  - Wiktionary tiếng Việt: câu ví dụ trong các mục từ tiếng Ê Đê.

Mỗi câu được chuẩn hoá dấu, kiểm tra bảng chữ, bỏ câu trùng với data/dataset và bỏ câu nằm trong 200 câu kiểm tra.
Câu ra ở trạng thái cho_duyet, riêng YPHIC là bo vì chấm mẫu không đạt. Chưa script nào đưa file này vào train.
Mẫu 100 cặp đã được chấm: chạy lại với --force sẽ xoá phần chấm, nên sao lưu mau_100_cau.tsv trước.
"""
from __future__ import annotations

import argparse
import csv
import random
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.core.ede_alphabet import is_valid_ede  # noqa: E402
from build_daily import CONV_DIR, TEST_FILE, clean, read_jsonl, read_sentences, sentence_key  # noqa: E402

FOLDER = ROOT / "data" / "raw" / "song_ngu"
OUTPUT, SAMPLE = FOLDER / "song_ngu.tsv", FOLDER / "mau_100_cau.tsv"
FIELDS = ["ma", "ede", "vi", "nguon", "vi_tri", "giay_phep", "tin_cay", "trang_thai"]
NOT_ASKED = "Chưa xin phép; nhóm dùng trong môn học"
# file có sẵn cột ede, vi, vi_tri: (file, nguồn, giấy phép, độ tin cậy)
TABLES = [
    ("ededic_bai_hoc.tsv", "ededic: bài học", NOT_ASKED, "cao"),
    ("su_thi.tsv", "Sử thi Ê Đê", NOT_ASKED, "cao"),
    ("tuc_ngu.tsv", "Tục ngữ Ê Đê (doi.org/10.5281/zenodo.8214115)", "CC BY 4.0", "cao"),
    ("nirv_giao_trinh.tsv", "NIRVLab/rhade-vietnamese-mt", "CC BY-NC 4.0", "vua"),
    ("ededic.tsv", "ededic: ví dụ trong từ điển", NOT_ASKED, "cao"),
]
PENDING, REJECTED = "cho_duyet", "bo"
YPHIC = "YPHIC/rhade_ttt_model_v01"
YPHIC_REVISION = "2812e6b0e5ac2e9e4ee33825d395ce23ce384e2a"
WIKTIONARY = "https://vi.wiktionary.org/w"
WIKI_SKIP = {"Ŏ", "ñ"}  # ví dụ minh hoạ chữ cái, không phải câu
WIKI_SWAPPED = {"djuê ana", "mdjiê"}  # trang có ví dụ viết ngược thứ tự hai thứ tiếng
HEADERS = {"User-Agent": "ede-vi-corpus-script/1.0"}


def normalize_ede(text: str) -> str:
    """NFC, một kiểu dấu nháy, và đổi dấu ˇ gõ nhầm trên nguyên âm thành dấu ˘ (hě -> hĕ); č giữ nguyên."""
    text = re.sub("[’‘ʼ`]", "'", clean(text))
    marks = re.sub("([aeiouAEIOU][\u0302\u031b]*)\u030c", "\\1\u0306", unicodedata.normalize("NFD", text))
    return unicodedata.normalize("NFC", marks)


def ede_key(text: str) -> str:
    """Khoá so câu Ê Đê: bỏ qua hoa thường và dấu câu nhưng giữ mọi dấu của chữ."""
    return " ".join(re.findall("[\\w\u0300-\u036f']+", normalize_ede(text).lower()))


def plain_wikitext(text: str) -> str:
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text).replace("'''", "")
    return clean(text)


def wiki_examples(title: str, revision: int, wikitext: str) -> list[dict]:
    if title in WIKI_SKIP:
        return []
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", wikitext)
    rows = []
    for ede, vi in re.findall(r"\{\{ux\|rad\|([^|{}\n]+)\|([^|{}\n]+)", text):
        if title in WIKI_SWAPPED and "djuê ana" not in ede.lower():
            ede, vi = vi, ede
        rows.append({"ede": plain_wikitext(ede), "vi": plain_wikitext(vi), "nguon": f"Wiktionary: {title}",
                     "vi_tri": f"{WIKTIONARY}/index.php?oldid={revision}", "giay_phep": "CC BY-SA 4.0", "tin_cay": "vua"})
    return rows


def from_wiktionary() -> list[dict]:
    import requests  # noqa: PLC0415

    def query(**params) -> dict:
        reply = requests.get(f"{WIKTIONARY}/api.php", params={"action": "query", "format": "json", **params},
                             headers=HEADERS, timeout=60)
        reply.raise_for_status()
        return reply.json()["query"]

    members = query(list="categorymembers", cmtitle="Thể loại:Mục từ tiếng Ê Đê", cmlimit=500, cmnamespace=0)
    titles = [m["title"] for m in members["categorymembers"]]
    rows = []
    for i in range(0, len(titles), 50):
        pages = query(titles="|".join(titles[i:i + 50]), prop="revisions", rvprop="content|ids", rvslots="main")["pages"]
        for page in sorted(pages.values(), key=lambda p: p["title"]):
            revision = page["revisions"][0]
            rows += wiki_examples(page["title"], revision["revid"], revision["slots"]["main"]["*"])
    return rows


def from_yphic() -> list[dict]:
    import requests  # noqa: PLC0415
    url = f"https://huggingface.co/{YPHIC}/resolve/{YPHIC_REVISION}/data/rhade_ttt_training.json"
    reply = requests.get(url, headers=HEADERS, timeout=120)
    reply.raise_for_status()
    keep = {int(line) for line in read_sentences(FOLDER / "yphic_giu.txt")}
    # nguồn này viết lẫn "buôn" và "ƀuôn" (làng); dữ liệu của mình gần như luôn viết "ƀuôn"
    return [{"ede": re.sub(r"\bbuôn\b", "ƀuôn", normalize_ede(r["rhade"])), "vi": r["vietnamese"], "nguon": YPHIC,
             "vi_tri": f"id {r['id']}", "giay_phep": "OpenRAIL++", "tin_cay": "thap",
             "trang_thai": REJECTED}  # chấm 50 câu thì 8 câu sai, xem mau_yphic_50_cau.tsv
            for r in reply.json() if r["id"] in keep]


def from_slides() -> list[dict]:
    with (FOLDER / "ama_sakin_chep_tay.tsv").open(encoding="utf-8", newline="") as src:
        return [{"ede": r["ede"], "vi": r["vi"], "nguon": "Ama Sakin, Học Tiếng Ê-Đê",
                 "vi_tri": f"https://youtu.be/{r['video']}?t={r['giay']}", "giay_phep": "Chủ kênh cho phép, dùng trong môn học",
                 "tin_cay": "cao"}
                for r in csv.DictReader(src, delimiter="\t")]


def from_tables() -> list[dict]:
    return [{**row, "nguon": source, "giay_phep": licence, "tin_cay": trust}
            for name, source, licence, trust in TABLES for row in read_tsv(FOLDER / name)]


def known_ede() -> set[str]:
    paths = [p for name in ("dataset", "dataset_noi") for p in (ROOT / "data" / name).glob("*.jsonl")]
    return {ede_key(r["ede"]) for p in paths if p.name != "rejected.jsonl" for r in read_jsonl(p)}


def select(rows: Iterable[dict], known: set[str], held_out: set[str]) -> tuple[list[dict], Counter]:
    """Chuẩn hoá và giữ câu hợp lệ, chưa có. Trả về các câu giữ lại và số câu bị bỏ theo lý do."""
    seen, kept, dropped = set(known), [], Counter()
    for row in rows:
        ede, vi = normalize_ede(row["ede"]), clean(row["vi"])
        key = ede_key(ede)
        if not vi or not is_valid_ede(ede):
            dropped["có ký tự ngoài bảng chữ Ê Đê"] += 1
        elif key in seen:
            dropped["trùng câu đã có"] += 1
        elif sentence_key(vi) in held_out:
            dropped["nằm trong 200 câu kiểm tra"] += 1
        else:
            seen.add(key)
            kept.append({**row, "ma": f"SN{len(kept) + 1:05}", "ede": ede, "vi": vi,
                         "trang_thai": row.get("trang_thai", PENDING)})
    return kept, dropped


def read_tsv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def write_tsv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fields, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def reviewed() -> bool:
    changed = any(r["trang_thai"] != (REJECTED if r["nguon"] == YPHIC else PENDING) for r in read_tsv(OUTPUT))
    return changed or any(r["dung_sai"] for r in read_tsv(SAMPLE))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="ghi đè cả khi đã có người duyệt")
    args = parser.parse_args()
    if reviewed() and not args.force:
        raise SystemExit("DỪNG: file đã có người duyệt, chạy lại sẽ mất công duyệt. Sao lưu rồi thêm --force nếu vẫn muốn.")
    held_out = {sentence_key(s) for s in read_sentences(CONV_DIR / TEST_FILE)}
    kept, dropped = select([*from_slides(), *from_tables(), *from_wiktionary(), *from_yphic()], known_ede(), held_out)
    write_tsv(OUTPUT, FIELDS, kept)
    sample = sorted(random.Random(42).sample(kept, min(100, len(kept))), key=lambda r: r["ma"])
    write_tsv(SAMPLE, ["ma", "ede", "vi", "tin_cay", "dung_sai", "nguoi_doc", "ghi_chu"], sample)
    print(f"Giữ {len(kept)} cặp:", dict(Counter(r["nguon"].split(": ")[0] if "Wik" in r["nguon"] else r["nguon"] for r in kept)))
    print("Bỏ:", dict(dropped))


if __name__ == "__main__":
    main()
