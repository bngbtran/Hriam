#!/usr/bin/env python3
"""Cách đọc và giọng đọc cho chữ Ê Đê bất kỳ.

    python scripts/ede_tts.py "Kbâo"                      # in cách đọc: cơ-bâu
    python scripts/ede_tts.py "Si anăn ih?" --out a.wav   # thêm file âm thanh
    python scripts/ede_tts.py --file words.txt --out-dir data/speech/tts

Bản hiện tại (v0, "giọng máy, gần đúng"): chuyển chữ Ê Đê thành cách đọc theo chính tả tiếng Việt, rồi đọc bằng
mô hình TTS tiếng Việt MMS (facebook/mms-tts-vie, giấy phép CC-BY-NC). Phát âm chỉ gần đúng: tiếng Ê Đê có
âm tiếng Việt không có (nguyên âm ngắn, cụm phụ âm đầu, h cuối). Bản sau sẽ fine-tune chính mô hình này trên
giọng giáo viên trong dữ liệu data/speech/ khi đã có lời chép.

Quy tắc chuyển (giống cách sách dạy tiếng Ê Đê ghi "cách đọc", ví dụ Ami: a-mí):
- Tách âm tiết: phụ âm giữa hai nguyên âm thuộc âm tiết sau (A-diê, ê-sei).
- Cụm phụ âm đầu đọc tách, thêm "ơ": Kbâo -> cơ-bâu, mnuih -> mơ-nui, Hmư̆ -> hơ-mư.
- Nguyên âm ngắn (dấu trăng) đọc như nguyên âm thường: ĕ -> e, ŏ -> o, ŭ -> u, ơ̆ -> â; âo -> âu.
- Phụ âm: č -> ch, ñ -> nh, ƀ -> b, d -> đ, j -> gi, w -> o/u, k -> c (k trước i, e, ê).
- Phụ âm cuối: k -> c, č -> ch, ñ -> nh, h bỏ, l -> n.
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TTS_REPO = "facebook/mms-tts-vie"
BREVE, CIRCUMFLEX, HORN = "̆", "̂", "̛"

ONSET_DIGRAPHS = ("čh", "ch", "kh", "ph", "th", "bh", "dh", "gh", "tr", "ng", "nh")
ONSET_MAP = {"ƀ": "b", "bh": "b", "č": "ch", "čh": "ch", "d": "đ", "dh": "đ", "ñ": "nh", "j": "gi", "q": "c",
             "f": "ph", "z": "gi", "x": "x"}
CODA_MAP = {"k": "c", "č": "ch", "ñ": "nh", "h": "", "l": "n", "r": "", "w": "u", "s": "t", "b": "p", "ƀ": "p",
            "d": "t", "đ": "t", "g": "c", "j": "ch", "y": "i"}
NUCLEUS_FIX = (("âo", "âu"), ("êo", "êu"), ("ăo", "ao"))


def graphemes(word: str) -> list[str]:
    """Tách thành từng chữ cái kèm dấu (ê̆ là một chữ)."""
    return re.findall(r"[^̀-ͯ][̀-ͯ]*", unicodedata.normalize("NFC", word))


def base(g: str) -> str:
    return unicodedata.normalize("NFD", g)[0].lower()


def is_vowel(gs: list[str], i: int) -> bool:
    b = base(gs[i])
    if b == "y":  # y đứng trước nguyên âm là phụ âm (Yang), còn lại là nguyên âm (Y, ky)
        return not (i + 1 < len(gs) and base(gs[i + 1]) in "aeiou")
    return b in "aeiou"


def plain_vowel(g: str) -> str:
    """Bỏ dấu trăng của nguyên âm ngắn (giữ ă vì tiếng Việt cũng có); ơ̆ đọc như â."""
    nfd = unicodedata.normalize("NFD", g.lower())
    if BREVE in nfd and nfd[0] != "a":
        if HORN in nfd and nfd[0] == "o":
            return "â"
        nfd = nfd.replace(BREVE, "")
    return unicodedata.normalize("NFC", nfd)


def split_onset(cons: list[str]) -> list[str]:
    """Chia cụm phụ âm đầu thành từng đơn vị phát âm, ưu tiên chữ ghép (čh, ng, tr...)."""
    text, units = "".join(cons).lower(), []
    while text:
        unit = next((d for d in ONSET_DIGRAPHS if text.startswith(d)), text[0])
        units.append(unit)
        text = text[len(unit):]
    return units


def vi_onset(unit: str, nucleus: str) -> str:
    """Viết phụ âm đầu theo chính tả tiếng Việt (c/k, g/gh, ng/ngh, gi trước i)."""
    first = nucleus[:1]
    front = first in ("i", "e", "ê", "y")
    if unit == "k":
        return "k" if front else "c"
    if unit == "g":
        return "gh" if front else "g"
    if unit == "ng":
        return "ngh" if front else "ng"
    if unit == "j":
        return "g" if first == "i" else "gi"
    if unit == "w":
        return "o" if first in ("a", "ă", "e") else "u"
    return ONSET_MAP.get(unit, unit)


def respell_word(word: str) -> list[str]:
    """Một từ Ê Đê -> các âm tiết đọc theo chính tả tiếng Việt."""
    gs = graphemes(word)
    if not gs:
        return []
    vowels = [is_vowel(gs, i) for i in range(len(gs))]
    if not any(vowels):  # không có nguyên âm (chữ viết tắt...): đánh vần từng chữ
        return [g.lower() for g in gs if g.isalpha()]
    syllables, i = [], 0
    while i < len(gs):
        onset = []
        while i < len(gs) and not vowels[i]:
            onset.append(gs[i])
            i += 1
        nucleus = []
        while i < len(gs) and vowels[i]:
            nucleus.append(plain_vowel(gs[i]))
            i += 1
        coda = []
        if not any(vowels[i:]):  # âm tiết cuối: phụ âm còn lại là phụ âm cuối
            coda, i = gs[i:], len(gs)
        if not nucleus:
            continue
        nuc = "".join(nucleus)
        for a, b in NUCLEUS_FIX:
            nuc = nuc.replace(a, b)
        units = split_onset(onset) if onset else []
        for unit in units[:-1]:  # cụm phụ âm đầu: các phụ âm trước đọc tách thành "Cơ"
            syllables.append(vi_onset(unit, "ơ") + "ơ")
        head = vi_onset(units[-1], nuc) if units else ""
        if head == "gi" and nuc.startswith("i"):
            head = "g"
        tail = "".join(CODA_MAP.get(u, u) for u in split_onset(coda)) if coda else ""
        syllables.append(head + nuc + tail)
    return syllables


def respell(text: str) -> tuple[str, str]:
    """Trả (cách đọc để hiển thị, chuỗi đưa vào TTS). Ví dụ 'Kbâo, Hjan!' -> ('cơ-bâu, hơ-gian!', ...)."""
    shown, spoken = [], []
    text = unicodedata.normalize("NFC", text).replace("ɓ", "ƀ").replace("Ɓ", "Ƀ")  # B có móc hay bị gõ nhầm cho ƀ
    for token in re.findall(r"[\ẁ-ͯ'’]+|[^\w\s]", text):
        if re.match(r"[\ẁ-ͯ]", token) and not token.isdigit():
            # dấu nháy là ranh giới âm tiết (Hơ'ĕč, Ê'đê): đọc từng phần riêng
            sylls = [s for part in re.split(r"['’]", token) for s in respell_word(part)]
            shown.append("-".join(sylls))
            spoken.append(" ".join(sylls))
        elif token.isdigit():
            shown.append(token)
            spoken.append(token)
        else:
            shown.append(token)
            if token in ",.;:?!":
                spoken.append(",")
    display = re.sub(r"\s+([,.;:?!])", r"\1", " ".join(shown))
    tts = re.sub(r"(\s*,\s*)+", ", ", " ".join(spoken)).strip(" ,")
    return display, tts


class Speaker:
    """Đọc chuỗi đã chuyển bằng MMS-TTS tiếng Việt. Cùng câu luôn ra cùng âm thanh (cố định seed)."""

    def __init__(self, repo: str = TTS_REPO, speaking_rate: float = 0.85):
        from transformers import AutoTokenizer, VitsModel  # noqa: PLC0415
        self.model = VitsModel.from_pretrained(repo).eval()
        self.model.speaking_rate = speaking_rate  # chậm hơn một chút cho người học
        self.tokenizer = AutoTokenizer.from_pretrained(repo)
        self.sampling_rate = self.model.config.sampling_rate

    def say(self, ede_text: str):
        import numpy as np  # noqa: PLC0415
        import torch  # noqa: PLC0415
        _, tts = respell(ede_text)
        if not tts:
            return np.zeros(0, np.float32)
        torch.manual_seed(0)
        with torch.inference_mode():
            return self.model(**self.tokenizer(tts, return_tensors="pt")).waveform[0].numpy()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("text", nargs="?", help="chữ Ê Đê cần đọc")
    parser.add_argument("--file", type=Path, help="file văn bản, mỗi dòng một từ/câu")
    parser.add_argument("--out", type=Path, help="lưu âm thanh của TEXT vào file .wav")
    parser.add_argument("--out-dir", type=Path, help="với --file: lưu mỗi dòng thành một .wav trong thư mục này")
    parser.add_argument("--rate", type=float, default=0.85, help="tốc độ đọc (1 là bình thường)")
    args = parser.parse_args()
    lines = [args.text] if args.text else []
    if args.file:
        lines += [ln.strip() for ln in args.file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        parser.error("cần TEXT hoặc --file")
    speaker = None
    if args.out or args.out_dir:
        import soundfile as sf  # noqa: PLC0415
        speaker = Speaker(speaking_rate=args.rate)
        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
    for i, line in enumerate(lines):
        display, _ = respell(line)
        print(f"{line}  ->  {display}")
        if speaker:
            path = args.out if (args.out and i == 0 and args.text) else (args.out_dir or Path(".")) / f"{i:03d}.wav"
            sf.write(path, speaker.say(line), speaker.sampling_rate)
    if speaker:
        print("Lưu ý: giọng máy tiếng Việt, phát âm gần đúng (v0).", file=sys.stderr)


if __name__ == "__main__":
    main()
