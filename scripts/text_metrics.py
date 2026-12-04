"""Căn hai chuỗi chữ cái để tính CER và tỉ lệ đọc đúng chữ đặc biệt."""

from __future__ import annotations

from collections.abc import Collection, Sequence


def align(ref: Sequence[str], hyp: Sequence[str]) -> tuple[int, list[bool]]:
    """Trả (khoảng cách Levenshtein, từng chữ của ref có khớp đúng hay không)."""
    d = [[i + j if not i * j else 0 for j in range(len(hyp) + 1)] for i in range(len(ref) + 1)]
    for i in range(1, len(ref) + 1):
        for j in range(1, len(hyp) + 1):
            sub = d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1])
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, sub)
    ok, i, j = [False] * len(ref), len(ref), len(hyp)
    while i and j:
        if d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ok[i - 1] = ref[i - 1] == hyp[j - 1]
            i, j = i - 1, j - 1
        elif d[i][j] == d[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return d[-1][-1], ok


def cer(ref: Sequence[str], hyp: Sequence[str]) -> float:
    """Tỉ lệ lỗi ký tự."""
    return align(ref, hyp)[0] / max(1, len(ref))


def recall(ref: Sequence[str], hyp: Sequence[str], letters: Collection[str]) -> tuple[int, int]:
    """(số chữ thuộc `letters` đọc đúng, tổng số chữ đó trong ref)."""
    _, ok = align(ref, hyp)
    hits = [o for g, o in zip(ref, ok, strict=True) if g in letters]
    return sum(hits), len(hits)
