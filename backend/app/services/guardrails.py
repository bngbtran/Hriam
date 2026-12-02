"""Hậu kiểm câu trả lời của trợ lý: từ Ê Đê nào không đến từ công cụ tra cứu thì chặn.

Một từ bị coi là từ Ê Đê khi có chữ chỉ Ê Đê dùng (ƀ č ñ ĕ ơ̆...), hoặc là từ đầu mục trong từ điển và không phải
tiếng Việt, hoặc không viết được theo cấu tạo âm tiết tiếng Việt. Không bắt được từ bịa trùng hình với một âm tiết
tiếng Việt (ví dụ "nao"), nên câu trả lời của LLM còn bị yêu cầu không viết tiếng Ê Đê.
"""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy.orm import Session

from ..core.ede_alphabet import SPECIAL, graphemes
from ..core.text import search_key, words
from .lexicon import term_index

SAFE_ANSWER = "Mình chưa có thông tin đã kiểm chứng cho câu này. Bạn hỏi một từ cụ thể để mình tra từ điển, hoặc gửi câu hỏi cho người bản ngữ."
# tên riêng và từ mượn hay gặp trong câu trả lời tiếng Việt
ALLOWED = {"hriăm", "ê", "đê", "ede", "đắk", "lắk", "ai", "email", "web", "website", "app", "ok", "online", "video", "audio",
           "internet", "google", "youtube", "facebook"}
SYLLABLE = re.compile(
    r"(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnpqrstvx])?"
    r"(?:[iuo]?[aăâeêioôơuưy]{1,3})(?:ch|ng|nh|[cmnpt])?")


def _without_tone(word: str) -> str:
    nfd = unicodedata.normalize("NFD", word.lower())
    return unicodedata.normalize("NFC", "".join(c for c in nfd if c not in "̣̀́̃̉"))


def looks_vietnamese(word: str) -> bool:
    return bool(SYLLABLE.fullmatch(_without_tone(word)))


def ungrounded_words(db: Session, answer: str, grounded: list[str]) -> list[str]:
    """Các từ Ê Đê trong câu trả lời không xuất hiện trong `grounded` (kết quả công cụ và câu hỏi của người dùng)."""
    term_index.ensure(db)
    known = {search_key(w) for text in grounded for w in words(text)} | ALLOWED
    vietnamese = {w for key in term_index.vi for w in key.split()}
    bad = []
    for word in words(answer):
        key = search_key(word)
        if key in known or key.isascii() and len(key) == 1:
            continue
        special = any(g in SPECIAL for g in graphemes(key))
        in_lexicon = key in term_index.ede and key not in vietnamese
        if special or in_lexicon or not looks_vietnamese(key):
            bad.append(word)
    return bad
