"""Bảng chữ Ê Đê và validator. Sửa LETTERS khi người bản ngữ góp ý; mọi nơi khác đọc từ đây."""

from __future__ import annotations

import re
import unicodedata


def _letters(text: str) -> tuple[str, ...]:
    return tuple(unicodedata.normalize("NFC", c) for c in text.split())


# Theo video "Bảng chữ cái Chữ Êđê" (j-SmDdj0yxU), cộng "l" (bảng trong video không có chữ này).
LETTERS = _letters(
    "a ă â b ƀ č d đ e ĕ ê ê̆ g h i ĭ j k l m n ñ o ŏ ô ô̆ ơ ơ̆ p r s t u ŭ ư ư̆ w y"
)
# Chữ chỉ Ê Đê có, tiếng Việt không có: dùng để chấm OCR.
SPECIAL = frozenset(_letters("ƀ č ĕ ê̆ ĭ ñ ŏ ô̆ ơ̆ ŭ ư̆"))
PUNCTUATION = " .,;:?!'’\"()-–/"


def graphemes(text: str) -> list[str]:
    """Tách chữ cái kèm dấu kết hợp: 'mơ̆ng' -> ['m', 'ơ̆', 'n', 'g']."""
    return re.findall(r"[^̀-ͯ][̀-ͯ]*", unicodedata.normalize("NFC", text))


def invalid_chars(text: str) -> list[str]:
    """Các ký tự không thuộc bảng chữ Ê Đê và dấu câu cho phép."""
    return [g for g in graphemes(text.lower()) if g not in LETTERS and g not in PUNCTUATION]


def is_valid_ede(text: str) -> bool:
    """Chuỗi có ít nhất một chữ cái và chỉ gồm ký tự Ê Đê cùng dấu câu."""
    return any(g in LETTERS for g in graphemes(text.lower())) and not invalid_chars(text)
