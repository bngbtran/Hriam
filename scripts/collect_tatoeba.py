#!/usr/bin/env python3
"""Lọc câu tiếng Việt đời thường từ Tatoeba để có thêm câu cần dịch: data/raw/hoi_thoai/cau_them_tatoeba.tsv.

    python scripts/collect_tatoeba.py                  # tải bản xuất mới nhất
    python scripts/collect_tatoeba.py --input vie.tsv.bz2

Tatoeba là kho câu do người dùng viết, giấy phép CC BY 2.0 FR: phải ghi nguồn nên giữ mã câu và tên người viết.
Câu xếp theo độ thông dụng của từ, để người dịch làm từ trên xuống là được câu hữu ích trước.
"""
from __future__ import annotations

import argparse
import bz2
import csv
import math
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_daily import CONV_DIR, TEST_FILE, clean, read_sentences, sentence_key  # noqa: E402

URL = "https://downloads.tatoeba.org/exports/per_language/vie/vie_sentences_detailed.tsv.bz2"
OUTPUT = CONV_DIR / "cau_them_tatoeba.tsv"
FIELDS = ["cau", "ma_tatoeba", "nguoi_viet"]
MIN_WORDS, MAX_WORDS, MAX_OVERLAP = 3, 15, 0.8
MIN_COUNT = 3  # từ chỉ gặp 1–2 lần phần lớn là gõ sai hoặc tên riêng nước ngoài
# tên riêng thường gặp trong văn nói ở Việt Nam; câu có tên riêng khác (Tom, Boston…) thì bỏ
NAMES = {"Việt", "Nam", "Hà", "Nội", "Sài", "Gòn", "Đà", "Nẵng", "Huế", "Đắk", "Lắk", "Tết", "Anh", "Kinh", "Ê", "Đê"}
# chủ đề không hợp để nhờ người dịch: bạo lực, tình dục, chính trị, tôn giáo
AVOID = re.compile(
    r"\b(?:giết|tự tử|tự sát|súng|bom|khủng bố|chiến tranh|quân đội|cộng sản|tổng thống|đảng|chính trị|chính phủ|biểu tình|"
    r"tình dục|khỏa thân|khoả thân|cưỡng|hiếp|làm tình|mại dâm|đĩ|đồng tính|ma túy|ma tuý|chúa|kinh thánh|đạo hồi|hồi giáo|"
    r"do thái|phát xít|nô lệ|xác chết|đồ ngu|mẹ kiếp|khốn|chết tiệt|đít|cứt|địt|lồn|cặc|vãi|esperanto|tatoeba)\b", re.I)
VIETNAMESE = re.compile(r"[a-zàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ ,.?!]+", re.I)
MARKED = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)


def is_everyday(text: str) -> bool:
    words = text.split()
    if not MIN_WORDS <= len(words) <= MAX_WORDS or not VIETNAMESE.fullmatch(text) or not MARKED.search(text):
        return False
    if text[-1] not in ".?!" or not text[0].isupper() or AVOID.search(text):
        return False
    inner = re.findall(r"(?<![.?!] )(?<!^)\b[^\W\d_]+", text)
    return all(w[0].islower() or w in NAMES for w in inner)


def select(rows: list[tuple[str, str, str]], taken: set[str]) -> list[dict]:
    """Bỏ câu không hợp, trùng hoặc gần trùng (trùng từ 80% số từ trở lên), rồi xếp câu có từ thông dụng lên trước."""
    found: dict[str, dict] = {}
    for number, text, author in rows:
        text = re.sub(r"\s+([,.?!])", r"\1", clean(text))
        key = sentence_key(text)
        if is_everyday(text) and key not in taken and key not in found:
            found[key] = {"cau": text, "ma_tatoeba": number, "nguoi_viet": author}
    # đếm trên chữ viết thường trong câu gốc: "Tom" đứng đầu câu không được tính là một từ tiếng Việt
    lower = Counter(w for _, text, _ in rows for w in set(re.findall(r"[^\W\d_]+", text)) if w[0].islower())
    names = {n.lower() for n in NAMES}
    found = {k: v for k, v in found.items() if all(lower[w] >= MIN_COUNT or w in names for w in k.split())}
    counts = Counter(w for key in found for w in set(key.split()))

    def rarity(key: str) -> float:
        words = key.split()
        return sum(-math.log(counts[w] / len(found)) for w in words) / len(words)

    kept: list[dict] = []
    by_word: dict[str, list[set[str]]] = {}
    for key in sorted(found, key=lambda k: (rarity(k), k)):
        words = set(key.split())
        rarest = sorted(words, key=lambda w: (counts[w], w))
        # hai câu giống nhau từ 80% luôn có chung ít nhất một trong vài từ hiếm nhất, nên chỉ cần so trong nhóm đó
        probe = rarest[:len(words) - math.ceil(MAX_OVERLAP * len(words)) + 1]
        if any(len(words & other) / len(words | other) >= MAX_OVERLAP for w in probe for other in by_word.get(w, [])):
            continue
        for w in probe:
            by_word.setdefault(w, []).append(words)
        kept.append(found[key])
    return kept


def read_export(data: bytes) -> list[tuple[str, str, str]]:
    lines = bz2.decompress(data).decode("utf-8").splitlines()
    return [(p[0], p[2], p[3]) for line in lines if len(p := line.split("\t")) >= 4]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, help="file .tsv.bz2 đã tải sẵn")
    args = parser.parse_args()
    if args.input:
        data = args.input.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=120) as reply:
            data = reply.read()
    taken = {sentence_key(s) for name in ("cau_can_dich.txt", TEST_FILE) for s in read_sentences(CONV_DIR / name)}
    rows = read_export(data)
    kept = select(rows, taken)
    with OUTPUT.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(kept)
    print(f"Giữ {len(kept)} / {len(rows)} câu -> {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
