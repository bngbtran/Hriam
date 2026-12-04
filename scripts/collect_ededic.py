#!/usr/bin/env python3
"""Thu câu ví dụ song ngữ của từ điển Êđê – Việt trực tuyến (ededic.thaiphong.net) vào data/raw/song_ngu/ededic.tsv.

    python scripts/collect_ededic.py            # hỏi trang web, khoảng 1 yêu cầu mỗi giây; dừng giữa chừng chạy lại được
    python scripts/collect_ededic.py --offline  # chỉ tạo lại file tsv từ kết quả đã lưu trong runs/ededic.jsonl

Trang chỉ trả tối đa 50 mục mỗi lần tìm, nên script tìm theo tiền tố và kéo dài tiền tố khi gặp đủ 50 mục.
Chỉ tìm những tiền tố có thật trong từ vựng đã duyệt để không gửi yêu cầu thừa.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.core.ede_alphabet import is_valid_ede  # noqa: E402
from collect_bilingual import FOLDER, HEADERS, ede_key, normalize_ede, write_tsv  # noqa: E402
from build_daily import clean  # noqa: E402
from speech_dataset import EdeVocab  # noqa: E402

URL = "https://ededic.thaiphong.net/ajax.php"
CACHE = ROOT / "runs" / "ededic.jsonl"
OUTPUT = FOLDER / "ededic.tsv"
LIMIT, MAX_PREFIX = 50, 14
MIN_WORDS = 3  # ngắn hơn là cụm từ, đã có nhiều trong từ điển
VULGAR = re.compile(r"\b(?:đĩ|hãm hiếp|hiếp đàn bà)\b", re.I)
# lỗi gõ tiếng Việt của trang, gặp khi đọc mẫu
TYPOS = {"Mua dâng từng thứ": "Mua dần từng thứ", "nhát trí": "nhất trí", "viễn vông": "viển vông"}
LETTERS = "abcdeghijklmnoprstuwy'"
VIETNAMESE_TONE = re.compile("[̣̀́̃̉]")


def texts(block: str, name: str) -> list[str]:
    found = re.findall(rf'(?s)<(?:div|p|span)\s+class="{name}">(.*?)</(?:div|p|span)>', block)
    return [clean(html.unescape(re.sub(r"<[^>]+>", "", t))) for t in found]


def parse(page: str) -> list[dict]:
    """Mỗi mục từ: ev là từ Ê Đê, de/dv là ví dụ Ê Đê và nghĩa, de2/dv2 là ví dụ ở chiều Việt – Ê Đê."""
    names = {"ev": "ev", "de": "evvde", "dv": "evvdv", "de2": "vevde", "dv2": "vevdv"}
    return [{key: texts(block, name) for key, name in names.items()}
            for block in page.split('<div class="edechimuc">')[1:]]


def is_vietnamese(text: str) -> bool:
    """Có dấu thanh tiếng Việt. Chữ Ê Đê không có dấu thanh, riêng ñ là dấu ngã trên n."""
    import unicodedata  # noqa: PLC0415
    return bool(VIETNAMESE_TONE.search(unicodedata.normalize("NFD", text.replace("ñ", "n").replace("Ñ", "N"))))


def examples(entries: list[dict]) -> list[dict]:
    """Cặp ví dụ đã chuẩn hoá, không trùng. Trang có chỗ ghi ngược hai thứ tiếng thì đổi lại."""
    rows: dict[str, dict] = {}
    for entry in entries:
        word = (entry["ev"] or [""])[0]
        for ede_side, vi_side in ((entry["de"], entry["dv"]), (entry["de2"], entry["dv2"])):
            if len(ede_side) != len(vi_side):
                continue
            for ede, vi in zip(ede_side, vi_side, strict=True):
                if is_vietnamese(ede) and not is_vietnamese(vi):
                    ede, vi = vi, ede
                ede, vi = normalize_ede(ede).lstrip(" :;,.-"), clean(vi).lstrip(" :;,.-")
                for wrong, right in TYPOS.items():
                    vi = vi.replace(wrong, right)
                key = ede_key(ede)
                if (len(key.split()) >= MIN_WORDS and len(vi.split()) >= 2 and is_valid_ede(ede) and not is_vietnamese(ede)
                        and not re.search(r"[()+/=…]|\.\.", ede + vi) and not VULGAR.search(vi)):
                    rows.setdefault(key, {"ede": ede, "vi": vi, "vi_tri": f"mục từ {normalize_ede(word)}"})
    return list(rows.values())


def load_cache() -> dict[str, list[dict]]:
    if not CACHE.exists():
        return {}
    return {d["q"]: d["r"] for d in map(json.loads, CACHE.read_text(encoding="utf-8").splitlines())}


def crawl(done: dict[str, list[dict]], words: set[str]) -> None:
    import requests  # noqa: PLC0415
    prefixes = {w[:n] for w in words for n in range(1, MAX_PREFIX)}
    queue = deque(c for c in LETTERS if c in prefixes)
    CACHE.parent.mkdir(exist_ok=True)
    asked = 0
    with CACHE.open("a", encoding="utf-8") as out:
        while queue:
            prefix = queue.popleft()
            query = " " + prefix
            if query not in done:
                for attempt in range(5):
                    try:
                        reply = requests.post(URL, data={"search": query}, headers=HEADERS, timeout=60)
                        reply.raise_for_status()
                        break
                    except requests.RequestException as error:
                        if attempt == 4:
                            raise
                        print(error, flush=True)
                        time.sleep(20)
                reply.encoding = "utf-8"
                done[query] = parse(reply.text)
                out.write(json.dumps({"q": query, "r": done[query]}, ensure_ascii=False) + "\n")
                out.flush()
                asked += 1
                if asked % 50 == 0:
                    print(f"đã hỏi {asked}, còn {len(queue)} trong hàng đợi, đang ở '{prefix}'", flush=True)
                time.sleep(0.9)
            if len(done[query]) >= LIMIT:
                queue.extend(prefix + c for c in LETTERS if prefix + c in prefixes)
                if prefix in words:
                    queue.append(prefix + " ")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--offline", action="store_true", help="không gọi trang web")
    args = parser.parse_args()
    done = load_cache()
    if not args.offline:
        crawl(done, set(EdeVocab.load().by_base))
    rows = examples([entry for entries in done.values() for entry in entries])
    rows.sort(key=lambda r: ede_key(r["ede"]))
    write_tsv(OUTPUT, ["ede", "vi", "vi_tri"], rows)
    print(f"xong: {len(done)} lần tìm, {len(rows)} cặp -> {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
