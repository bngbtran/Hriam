"""Tìm cặp từ Ê Đê – Việt trên các trang trong config/sources.yaml. Mọi kết quả đều kèm URL nguồn."""
from __future__ import annotations

import html
import re
import time
from functools import lru_cache
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import yaml

from ..core.config import ROOT
from ..core.ede_alphabet import is_valid_ede
from ..core.text import nfc, search_key

CONFIG = ROOT / "config" / "sources.yaml"
AGENT = "HriamBot/1.0 (educational dictionary)"
DELAY_S = 1.5
PAIR = re.compile(r"^\s*(?:[-•*]|\d+[.)])?\s*([^:=–|]{1,60}?)\s*(?:[:=|]|\s–\s)\s*([^:=|]{1,120}?)\s*$")


def allowed_sources() -> list[dict]:
    items = (yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}).get("sources") or [] if CONFIG.exists() else []
    return [s for s in items if s.get("allowed") is True and s.get("url") and s.get("license")]


def extract_pairs(page: str) -> list[tuple[str, str]]:
    """(Ê Đê, Việt) từ các dòng 'a : b' hoặc hai ô bảng cạnh nhau. Vế Ê Đê phải đúng bảng chữ."""
    page = re.sub(r"(?is)<(script|style).*?</\1>", " ", page)
    page = re.sub(r"(?i)</t[dh]>\s*<t[dh][^>]*>", " | ", page)
    page = re.sub(r"(?i)</?(b|i|em|strong|span|a|u)\b[^>]*>", "", page)
    pairs = []
    for line in html.unescape(re.sub(r"<[^>]+>", "\n", page)).splitlines():
        if m := PAIR.match(nfc(line)):
            ede, vi = m[1].strip(), m[2].strip()
            if is_valid_ede(ede):
                pairs.append((ede, vi))
    return pairs


@lru_cache(maxsize=64)
def fetch_pairs(url: str) -> tuple[tuple[str, str], ...]:
    parts = urlsplit(url)
    options = {"headers": {"User-Agent": AGENT}, "timeout": 20, "follow_redirects": True}
    answer = httpx.get(f"{parts.scheme}://{parts.netloc}/robots.txt", **options)
    if answer.status_code >= 500:
        return ()  # không đọc được robots.txt thì không crawl
    robots = RobotFileParser()
    robots.parse(answer.text.splitlines() if answer.status_code == 200 else [])
    if not robots.can_fetch(AGENT, url):
        return ()
    time.sleep(DELAY_S)
    page = httpx.get(url, **options)
    page.raise_for_status()
    return tuple(extract_pairs(page.text))


def find(vi_word: str) -> list[dict]:
    """Từ Ê Đê có nghĩa đúng bằng vi_word trên các trang được phép."""
    key, out = search_key(vi_word), []
    for source in allowed_sources():
        try:
            pairs = fetch_pairs(source["url"])
        except httpx.HTTPError:
            continue
        for ede, vi in pairs:
            if key in {search_key(p) for p in re.split(r"[,;/]", vi)}:
                out.append({"ede": ede, "source_url": source["url"], "license": source["license"]})
    return out
