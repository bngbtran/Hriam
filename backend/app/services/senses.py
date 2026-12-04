"""Từ đồng âm: tìm từ có nhiều nghĩa trong câu, đoán nghĩa theo ngữ cảnh, không chắc thì đưa lựa chọn để người dùng quyết.

Bảng HOMOGRAPHS chỉ mô tả nghĩa TIẾNG VIỆT và chỗ tra trong từ điển. Chữ Ê Đê luôn lấy từ từ điển đã duyệt (`lookup`,
`form`), không viết sẵn ở đây làm kết quả: từ điển bỏ mục nào thì lựa chọn đó tự mất chữ Ê Đê.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..core.text import nfc, search_key

TOKEN = re.compile(r"\d+|[^\W\d_]+(?:[̀-ͯ]*[^\W\d_]*)*")
MAX_OPTIONS = 4
# danh từ chỉ đơn vị: đứng sau số đếm
UNIT = ("con|cái|người|đứa|chiếc|quả|trái|cây|ngày|tháng|tuần|giờ|phút|lần|cuốn|quyển|bữa|bát|chén|ly|nhà|gian|ngôi|căn|bông|hạt|"
        "củ|ký|kí|kg|cân|mét|tuổi|đồng|hôm|câu|từ|chữ|bài|anh em|chị em|trăm|ngàn|nghìn|triệu|tỷ|mươi|bao|bó|gùi|thùng|học sinh")
VERB = ("đi|về|làm|ăn|uống|mua|bán|nói|bảo|hỏi|kể|dạy|cho|đang|đã|sẽ|sắp|vừa|thích|muốn|yêu|thương|ngủ|nấu|trồng|lái|đọc|viết|bị|"
        "rất|không|chưa|là|có|biết|chở|dẫn|đưa|gọi|mất|già|khoẻ|khỏe|ốm|bệnh|ở|ra|vào|lấy|chặt|bắt")
OWNER = "tôi|tao|em|mình|nó|cháu|bạn|anh ấy|chị ấy|chúng tôi|của|ơi"


@dataclass(frozen=True)
class Sense:
    meaning: str
    lookup: str = ""            # cụm tiếng Việt để tra từ điển; trống thì dùng chính từ đó
    form: str = ""              # chỉ nhận mục có chữ Ê Đê này, khi nhiều mục cùng một chữ tiếng Việt
    rewrite: str = ""           # viết lại từ này trước khi dịch máy để mô hình không hiểu nhầm nghĩa
    also: tuple[str, ...] = ()  # cách người dùng gọi nghĩa này khi trả lời
    cues: tuple[str, ...] = ()  # dấu hiệu ngữ cảnh; "_" là vị trí của từ


HOMOGRAPHS: dict[str, tuple[Sense, ...]] = {
    "ba": (
        Sense("số 3", also=("số ba", "số đếm", "con số"), cues=(rf"_ (?:{UNIT})\b", r"\b(?:số|thứ|mười|mươi|chục) _")),
        Sense("bố, cha", "bố", rewrite="bố", also=("bố", "cha", "người cha", "ba mẹ", "ba má"), cues=(
            rf"_ (?:{VERB}|{OWNER}|má|mẹ)\b", rf"_ con (?:{VERB})\b",
            rf"\b(?:má|mẹ|của|thương|nhớ|yêu|với|chào|hỏi|giúp|bảo|thưa|cùng|con) _(?! (?:{UNIT})\b)"))),
    "năm": (
        Sense("số 5", "số 5", also=("số năm", "số đếm", "con số"), cues=(rf"_ (?:{UNIT}|anh|chị)\b", r"\b(?:số|thứ|mười) _")),
        Sense("năm (thời gian, 12 tháng)", "năm", also=("thời gian", "12 tháng", "năm tháng", "năm học"), cues=(
            r"\b(?:một|hai|ba|bốn|sáu|bảy|tám|chín|\d+|nhiều|mấy|vài|mỗi|hàng|hằng|cả|đầu|cuối|sang|từng|lâu|bao nhiêu|trong) _",
            r"_ (?:nay|ngoái|mới|sau|trước|học|tới|xưa|ấy|đó|rồi|\d+)\b"))),
    "má": (
        Sense("má (hai bên mặt)", form="Miêng", also=("gò má", "mặt", "trên mặt"), cues=(
            r"\b(?:gò|đôi|bên|trên|lên|vào|hôn|xoa|hai) _", r"_ (?:lúm|hồng|đỏ|phúng|mũm|bầu|sưng|trái|phải)\b")),
        Sense("mẹ", "mẹ", rewrite="mẹ", also=("người mẹ", "má tôi", "ba má"), cues=(
            rf"_ (?:{VERB}|{OWNER}|ba)\b", r"\b(?:ba|bố|của|thương|nhớ|yêu|với|chào|hỏi|giúp|bảo|thưa|cùng) _"))),
    "đường": (
        Sense("con đường để đi", "con đường", rewrite="con đường", also=("con đường", "đường đi", "đi lại"), cues=(
            r"\b(?:trên|qua|ngoài|giữa|sang|làm|bên|dọc|lạc|chỉ|mở|đi|hỏi) _",
            r"_ (?:đi|về|đến|xa|dài|đất|nhựa|trơn|làng|lầy|phố|rừng|hẹp|rộng|vào)\b")),
        Sense("đường ăn (vị ngọt)", form="Sĭk", also=("đường ăn", "ngọt", "gia vị", "đường mía"), cues=(
            r"\b(?:ăn|mua|bỏ|thêm|ký|kí|kg|cân|muỗng|thìa|gói|bán|pha|nhiều|ít) _", r"_ (?:trắng|phèn|mía|ngọt|cát)\b"))),
    "đá": (
        Sense("hòn đá", "cục đá", rewrite="hòn đá", also=("hòn đá", "cục đá", "tảng đá", "viên đá"), cues=(
            r"\b(?:hòn|cục|tảng|viên|hang|trên|bằng|núi|khiêng|nhiều|lát|ném) _", r"_ (?:cuội|lớn|to|nặng|cứng|lăn)\b")),
        Sense("đá bằng chân", form="Čưng", also=("đá bóng", "động tác", "bằng chân", "đá banh"), cues=(
            r"_ (?:bóng|banh|cầu|nhau|vào|nó|tôi|trúng)\b", r"\b(?:bị|hay|đang|chơi|biết|trâu|bò|ngựa) _"))),
    "bò": (
        Sense("con bò", "con bò", also=("con bò", "trâu bò", "con vật", "thịt bò"), cues=(
            r"\b(?:con|đàn|nuôi|thịt|trâu|chăn|sữa|da|bán|mua|dắt|giữ|chuồng) _", r"_ (?:ăn|cái|đực|kéo|sữa|gặm)\b")),
        Sense("bò trên mặt đất (di chuyển)", form="Rui", also=("di chuyển", "bò lê", "tập bò", "trườn"), cues=(
            r"\b(?:tập|biết|đang|bé|kiến|rắn|sâu|bọ|cua) _", r"_ (?:lên|xuống|vào|ra|trên|qua|dưới|đi)\b"))),
    "sao": (
        Sense("ngôi sao trên trời", "ngôi sao", rewrite="ngôi sao", also=("ngôi sao", "trên trời"), cues=(
            r"\b(?:ngôi|nhiều|ngắm|ánh|trăng|đếm|trời) _", r"_ (?:trên|sáng)\b")),
        Sense("từ để hỏi (tại sao, làm sao)", form="Ya", also=("để hỏi", "câu hỏi", "tại sao", "làm sao"), cues=(
            r"\b(?:tại|làm|bị|thì|không) _", r"_ (?:vậy|thế|không|lại|mà|anh|em|bạn|nó)\b"))),
    "chín": (
        Sense("đã chín (quả, cơm)", form="Ksă", also=("quả chín", "trái chín", "nấu chín", "trái cây", "cơm chín"), cues=(
            r"\b(?:đã|chưa|nướng|nấu|quả|trái|chuối|lúa|cơm|thịt|xoài|mít|luộc|sắp) _",
            r"_ (?:rồi|chưa|cây|đỏ|vàng|rục|mọng)\b")),
        Sense("số 9", "số 9", also=("số chín", "số đếm", "con số"), cues=(rf"_ (?:{UNIT})\b", r"\b(?:số|thứ|mười|mươi) _"))),
    "câu": (
        Sense("câu cá", form="Wah", also=("câu cá", "đi câu", "cần câu"), cues=(
            r"\b(?:đi|cần|cắm|lưỡi|dây|ngồi) _", r"_ (?:cá|ếch|mực|tôm)\b")),
        Sense("câu nói, câu văn", form="Pruê̆", also=("câu nói", "câu văn", "lời nói"), cues=(
            r"\b(?:một|hai|ba|mấy|nói|đọc|viết|dịch|từng|đặt|nghe) _", r"_ (?:này|nói|văn|hỏi|chuyện|đó|trả lời|hát)\b"))),
    "rắn": (
        Sense("con rắn", "con rắn", rewrite="con rắn", also=("con rắn", "con vật"), cues=(
            r"\b(?:con|bắt|sợ|loài|bị) _", r"_ (?:cắn|độc|bò|lục|hổ)\b")),
        Sense("cứng, rắn chắc", "cứng", rewrite="cứng", also=("cứng", "rắn chắc"), cues=(
            r"\b(?:rất|đất|gỗ|đá|quá|chất) _", r"_ (?:chắc|như|quá|lắm)\b"))),
    "cổ": (
        Sense("cái cổ (bộ phận cơ thể)", form="Kkuê", also=("cái cổ", "cơ thể", "bộ phận"), cues=(
            r"\b(?:cái|đau|mỏi|quàng|đeo|hươu|trên|quanh|rửa) _", r"_ (?:áo|họng|dài|tôi|em|cao)\b")),
        Sense("cổ xưa", form="Đưm", also=("cổ xưa", "ngày xưa", "cổ tích", "xưa"), cues=(
            r"\b(?:đồ|nhà|thành|truyện|chuyện|đời|thời) _", r"_ (?:xưa|tích|truyền|đại)\b"))),
    "trái": (
        Sense("quả, trái cây", form="Boh", also=("quả", "trái cây", "hoa quả"), cues=(
            r"\b(?:hái|ăn|nhiều|mua|một|hai|ba|bốn|năm) _", r"_ (?:cây|cam|chuối|xoài|bơ|mít|bầu|dừa|ổi|ớt|bí|chín)\b")),
        Sense("bên trái", form="Điâo", also=("bên trái", "tay trái", "phía trái", "hướng"), cues=(
            r"\b(?:bên|tay|rẽ|phía|chân|quẹo|mắt|tai) _",))),
    "đậu": (
        Sense("hạt đậu, cây đậu", form="Êtak", also=("hạt đậu", "cây đậu", "đồ ăn", "đậu xanh"), cues=(
            r"\b(?:hạt|trồng|nấu|ăn|gốc|cây|hái|phơi) _", r"_ (?:xanh|đen|đỏ|phộng|phụng|nành)\b")),
        Sense("đậu xuống (chim, ruồi)", form="Gam", also=("chim đậu", "đậu trên cành", "đậu xuống"), cues=(
            r"\b(?:chim|ruồi|bướm|ong) _", r"_ (?:trên|xuống)\b")),
        Sense("thi đậu", form="Dưi", also=("thi đậu", "thi đỗ", "thi cử"), cues=(r"\bthi _", r"_ (?:đại học|kỳ thi|trường)\b"))),
    "đàn": (
        Sense("cây đàn (nhạc cụ)", form="Brô̆", also=("cây đàn", "nhạc cụ", "đánh đàn"), cues=(
            r"\b(?:đánh|chơi|cây|gảy|tiếng|học) _", r"_ (?:ghi ta|guitar|bầu)\b")),
        Sense("đàn, bầy", form="Phung", also=("bầy", "bầy đàn", "con vật", "đàn chim"), cues=(
            r"_ (?:bò|trâu|chim|gà|vịt|ong|kiến|cá|lợn|heo|dê|voi)\b",))),
    "chiếu": (
        Sense("chiếc chiếu để nằm", form="Añuê", also=("chiếc chiếu", "cái chiếu", "để nằm", "chăn chiếu"), cues=(
            r"\b(?:trải|cái|chiếc|nằm|manh|giũ|chăn|cuộn|dệt) _",)),
        Sense("chiếu phim, chiếu sáng", form="Mdah", also=("chiếu phim", "chiếu sáng", "phim"), cues=(
            r"\b(?:rạp|nắng|được) _", r"_ (?:phim|bóng|sáng|đèn|lên|vào)\b"))),
}
# cụm mà từ này không đứng riêng
NOT_ALONE = {"ba": r"_ (?:ba|lô|lăng|hoa|gai)\b|\bba _(?: |$)", "đá": r"\b(?:mưa|đanh|nước) _", "má": r"\brau _",
             "đàn": r"_ (?:ông|bà)\b", "sao": r"\bbản _|_ chép\b", "trái": r"_ (?:lại|phép|đất)\b",
             "cổ": r"_ (?:phần|động|vũ|chân|tay)\b", "câu": r"_ lạc\b", "đường": r"\b(?:thiên|gia) _"}
CLASSIFIERS = ("con", "ngôi", "hòn")


def tokens(text: str) -> list[str]:
    return [search_key(t) for t in TOKEN.findall(nfc(text))]


def mentions(text: str) -> list[tuple[str, int]]:
    """(từ, thứ tự xuất hiện trong câu) của các từ đồng âm đứng riêng."""
    toks, seen, out = tokens(text), {}, []
    for i, tok in enumerate(toks):
        if tok not in HOMOGRAPHS:
            continue
        nth = seen[tok] = seen.get(tok, -1) + 1
        marked = " ".join(toks[:i] + ["_"] + toks[i + 1:])
        if not (tok in NOT_ALONE and re.search(NOT_ALONE[tok], marked)):
            out.append((tok, nth))
    return out


def by_context(text: str, word: str, nth: int) -> int | None:
    """Nghĩa có nhiều dấu hiệu nhất quanh từ; bằng điểm hoặc không có dấu hiệu thì None (phải hỏi)."""
    toks = tokens(text)
    places = [i for i, t in enumerate(toks) if t == word]
    if nth >= len(places):
        return None
    marked = " ".join(toks[:places[nth]] + ["_"] + toks[places[nth] + 1:])
    scores = [sum(bool(re.search(c, marked)) for c in s.cues) for s in HOMOGRAPHS[word]]
    best = max(scores)
    return scores.index(best) if best and scores.count(best) == 1 else None


ORDINAL = {"1": 0, "một": 0, "đầu": 0, "đầu tiên": 0, "nhất": 0, "2": 1, "hai": 1, "nhì": 1, "3": 2, "4": 3, "bốn": 3, "tư": 3}
LEAD = re.compile(r"^(?:không(?: phải)?|à|ừ|dạ|vâng|ý|nghĩa|theo nghĩa|cái|lựa chọn|chọn|là|của|mình|tôi|em|muốn nói|muốn|nói|"
                  r"số(?= \d$)|thứ)\s+")
TAIL = re.compile(r"\s+(?:nhé|nha|đó|đấy|ạ|mà|cơ|thôi|á)$")


def read_reply(reply: str, options: list[dict]) -> int | None:
    """Người dùng trả lời câu hỏi chọn nghĩa bằng chữ: "1", "ý mình là bố", "nghĩa thứ hai"."""
    if "?" in reply or len(tokens(reply)) > 8:
        return None
    text = " ".join(tokens(reply))
    while True:
        short = TAIL.sub("", LEAD.sub("", text))
        names = [i for i, o in enumerate(options) if text in {search_key(n) for n in (o["meaning"], *o.get("also", []))}]
        if len(names) == 1:
            return names[0]
        if short == text:
            break
        text = short
    if text in ORDINAL and ORDINAL[text] < len(options):
        return ORDINAL[text]
    parts = [i for i, o in enumerate(options)
             if any(p and p == text for p in (" ".join(tokens(x)) for x in re.split(r"[,()]", o["meaning"])))]
    return parts[0] if len(parts) == 1 else None


def rewrite(text: str, picks: list[tuple[str, int, str]]) -> str:
    """Thay từ đồng âm bằng từ rõ nghĩa trước khi dịch máy: "Ba tôi" -> "Bố tôi"."""
    wanted = {(w, n): new for w, n, new in picks if new}
    seen: dict[str, int] = {}
    out, last, before = [], 0, ""
    for m in TOKEN.finditer(nfc(text)):
        key = search_key(m[0])
        nth = seen[key] = seen.get(key, -1) + 1
        new = wanted.get((key, nth))
        if new:
            first, _, rest = new.partition(" ")
            if rest and first in CLASSIFIERS and before in CLASSIFIERS + ("cục", "tảng", "viên"):
                new = rest  # đã có "con", "hòn" đứng trước
            out += [text[last:m.start()], new[:1].upper() + new[1:] if m[0][:1].isupper() else new]
            last = m.end()
        before = key
    return "".join(out) + text[last:]


def dictionary_options(entries: list[dict], source: str) -> list[dict]:
    """Một từ tra ra nhiều mục khác nghĩa thật sự -> các lựa chọn. Nhiều mục gần nghĩa thì trả [] để liệt kê hết như cũ."""
    if source == "vi":
        notes = {m[1] for e in entries if (m := re.search(r"\(([^)]+)\)", e["vi"]))}
        groups = [[e] for e in entries] if len(notes) >= 2 else []
    else:
        groups = []
        for e in entries:
            bag = set(tokens(e["vi"]))
            near = next((g for g in groups if bag & set(tokens(" ".join(x["vi"] for x in g)))), None)
            if near is None:
                groups.append([e])
            else:
                near.append(e)
    if len(groups) < 2:
        return []
    return [{"meaning": "; ".join(dict.fromkeys(e["vi"] for e in g)), "also": [], "entries": g} for g in groups[:MAX_OPTIONS]]
