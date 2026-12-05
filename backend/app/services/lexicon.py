"""Tra cứu Master Lexicon: tìm kiếm có phân trang, chi tiết mục từ, khớp thuật ngữ trong câu."""
from __future__ import annotations

import re
import threading
from collections import defaultdict

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.text import search_key, words
from ..models import CorpusExample, LexicalEntry, LexicalForm, LexicalSense, Source

MAX_NGRAM = 4
PAREN = re.compile(r"\([^)]*\)")
# Từ điển ghi "Con chó", "Cái ghế": hỏi "chó", "ghế" cũng phải ra. Không bỏ "sự", "người", "đồ" vì đổi nghĩa.
CLASSIFIERS = ("con", "cái", "cây", "quả", "củ", "chiếc")
# đã đọc cả 154 mục có loại từ: bỏ loại từ ở các mục này thì thành từ khác nghĩa ("con trai" -> "trai", "cây cối" -> "cối")
KEEP_WHOLE = {"con cưng", "con dâu", "con giời", "con gái", "con trai", "con ngươi", "con xì", "cái gì", "cái đó",
              "cây cối", "củ cải"}


def without_classifier(key: str) -> str:
    """ "con chó" -> "chó"; trả "" khi không mở đầu bằng loại từ hoặc bỏ đi thì sai nghĩa."""
    head, _, rest = key.partition(" ")
    return rest if head in CLASSIFIERS and rest and key not in KEEP_WHOLE else ""


class _TermIndex:
    """Chỉ mục trong bộ nhớ để khớp cụm từ dài nhất trong câu. Làm mới khi Master Lexicon thay đổi."""

    def __init__(self) -> None:
        self.version = 0
        self._built = -1
        self._lock = threading.Lock()
        self.ede: dict[str, list[dict]] = {}
        self.vi: dict[str, list[dict]] = {}
        self.examples: list[tuple[str, str, str, str, str]] = []  # (ede_key, vi_key, ede, vi, status)

    def vi_hits(self, key: str) -> list[dict]:
        """Mục khớp nghĩa tiếng Việt; "con lợn" mà từ điển chỉ ghi "lợn" thì trả mục "lợn"."""
        return self.vi.get(key) or self.vi.get(without_classifier(key)) or []

    def invalidate(self) -> None:
        self.version += 1

    def ensure(self, db: Session) -> None:
        if self._built == self.version:
            return
        with self._lock:
            if self._built == self.version:
                return
            ede, vi, by_entry = defaultdict(list), defaultdict(list), defaultdict(list)
            # chỉ lấy cột cần dùng: nạp đối tượng ORM kéo theo mọi quan hệ, chậm hàng chục giây với cả từ điển
            entry, sense = LexicalEntry, LexicalSense
            rows = db.execute(select(entry.id, entry.canonical_form, entry.normalized_form, sense.id, sense.status,
                                     sense.definition_vi, Source.code)
                              .join(entry, sense.entry_id == entry.id).outerjoin(Source, entry.source_id == Source.id)
                              .where(entry.status == "published", sense.status != "deprecated")
                              .order_by(entry.canonical_form, sense.sense_number))
            for entry_id, canonical, normalized, sense_id, status, definition, source in rows:
                item = {"entry_id": str(entry_id), "sense_id": str(sense_id), "status": status, "source": source}
                ede_item = {**item, "text": definition, "form": canonical}
                ede[normalized].append(ede_item)
                by_entry[entry_id].append(ede_item)
                for part in re.split(r"[,;]", PAREN.sub("", definition)):
                    key = search_key(part.strip(" .:"))
                    if key and len(key.split()) <= MAX_NGRAM:
                        vi[key].append({**item, "text": canonical, "form": definition})
            for key in [k for k in vi if without_classifier(k)]:
                # để sau nghĩa vốn có: "chăn" vẫn là chăn bò trước, rồi mới tới "cái chăn"
                have = {it["entry_id"] for it in vi.get(without_classifier(key), [])}
                vi[without_classifier(key)].extend({**it, "via": key} for it in vi[key] if it["entry_id"] not in have)
            for normalized, text, entry_id in db.execute(select(LexicalForm.normalized_form, LexicalForm.form_text,
                                                                LexicalForm.entry_id)):
                ede[normalized].extend({**it, "variant": text} for it in by_entry[entry_id])
            examples = [(search_key(e), search_key(v), e, v, status) for e, v, status in db.execute(
                select(CorpusExample.text_ede, CorpusExample.text_vi, CorpusExample.verification_status))]
            self.ede, self.vi, self.examples, self._built = dict(ede), dict(vi), examples, self.version


term_index = _TermIndex()


def lookup_terms(db: Session, text: str, source: str) -> list[dict]:
    """Khớp tham lam cụm dài nhất (tối đa 4 từ) theo từ điển của ngôn ngữ nguồn."""
    term_index.ensure(db)
    hits_for = term_index.ede.get if source == "ede" else term_index.vi_hits
    tokens = words(text)
    out, i = [], 0
    while i < len(tokens):
        for n in range(min(MAX_NGRAM, len(tokens) - i), 0, -1):
            surface = " ".join(tokens[i:i + n])
            hits = hits_for(search_key(surface))
            if hits or n == 1:
                senses = (hits or [])[:6]
                out.append({"term": surface, "senses": senses,
                            "verified": any(s["status"] == "verified" for s in senses)})
                i += n
                break
    return out


def entry_summary(entry: LexicalEntry) -> dict:
    return {
        "id": str(entry.id), "canonical_form": entry.canonical_form, "entry_type": entry.entry_type,
        "part_of_speech": entry.part_of_speech, "status": entry.status,
        "senses": [{"id": str(s.id), "sense_number": s.sense_number, "definition_vi": s.definition_vi,
                    "status": s.status} for s in entry.senses if s.status != "deprecated"],
        "variants": [f.form_text for f in entry.forms],
    }


def entry_detail(entry: LexicalEntry) -> dict:
    src = entry.source
    return {
        **entry_summary(entry),
        "language_code": entry.language_code, "loan_source": entry.loan_source, "notes": entry.notes,
        "forms": [{"form_text": f.form_text, "form_type": f.form_type, "is_preferred": f.is_preferred,
                   "notes": f.notes} for f in entry.forms],
        "senses": [{
            "id": str(s.id), "sense_number": s.sense_number, "definition_vi": s.definition_vi,
            "definition_ede": s.definition_ede, "part_of_speech": s.part_of_speech, "semantic_domain": s.semantic_domain,
            "usage_register": s.usage_register, "literal_or_figurative": s.literal_or_figurative, "status": s.status,
            "verification_level": s.verification_level, "verified_at": s.verified_at,
            "examples": [{"ede": se.example.text_ede, "vi": se.example.text_vi, "role": se.role,
                          "verification_status": se.example.verification_status} for se in
                         sorted(s.examples, key=lambda x: x.position)],
        } for s in entry.senses if s.status != "deprecated"],
        "provenance": {
            "source": {"code": src.code, "name": src.name, "reference": src.url_or_reference} if src else None,
            "source_ref": entry.source_ref,
            "license": {"name": src.license.spdx_id_or_custom_name, "review_status": src.license.review_status}
            if src and src.license else None,
            "updated_at": entry.updated_at,
        },
    }


def search(db: Session, q: str, lang: str = "auto"):
    """Trả câu lệnh select (để phân trang). lang: ede (tìm theo từ Ê Đê), vi (theo nghĩa), auto (cả hai)."""
    key = search_key(q)
    like = f"%{key}%"
    stmt = select(LexicalEntry).where(LexicalEntry.status == "published")
    if not key:
        return stmt.order_by(LexicalEntry.normalized_form)
    by_ede = or_(LexicalEntry.normalized_form.like(like),
                 LexicalEntry.id.in_(select(LexicalForm.entry_id).where(LexicalForm.normalized_form.like(like))))
    vi_keys = [like] + ([f"%{bare}%"] if (bare := without_classifier(key)) else [])
    by_vi = LexicalEntry.id.in_(select(LexicalSense.entry_id)
                                .where(or_(*(LexicalSense.definition_vi_key.like(k) for k in vi_keys))))
    cond = by_ede if lang == "ede" else by_vi if lang == "vi" else or_(by_ede, by_vi)
    # Khớp đúng trước, rồi bắt đầu bằng, rồi chứa; ngắn trước.
    rank = (LexicalEntry.normalized_form != key, ~LexicalEntry.normalized_form.like(f"{key}%"),
            func.length(LexicalEntry.normalized_form), LexicalEntry.normalized_form)
    return stmt.where(cond).order_by(*rank)


def similar_examples(db: Session, text: str, source: str, limit: int = 5) -> list[dict]:
    """Câu ví dụ song ngữ khớp nguyên câu hoặc chứa cụm cần dịch (gợi ý tham khảo, chưa phải bản dịch đã xác minh)."""
    term_index.ensure(db)
    key = search_key(text)
    if len(key) < 2:
        return []
    col = 0 if source == "ede" else 1
    exact, partial = [], []
    for row in term_index.examples:
        if row[col] == key:
            exact.append(row)
        elif len(partial) < limit * 4 and (key in row[col] or (len(row[col]) > 3 and row[col] in key)):
            partial.append(row)
    partial.sort(key=lambda r: abs(len(r[col]) - len(key)))
    return [{"ede": r[2], "vi": r[3], "exact": r in exact, "verification_status": r[4]}
            for r in (exact + partial)[:limit]]
