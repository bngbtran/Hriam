"""Phase 0: MMS có hỗ trợ tiếng Ê Đê (rad) không, và nên fine-tune TTS từ mô hình nào.

python scripts/check_mms.py            # chỉ kiểm tra tồn tại và độ phủ bảng chữ (cần mạng)
python scripts/check_mms.py --synth    # thêm: sinh 5 câu từ mỗi mô hình ứng viên, chấm sơ bộ

Kiểm tra tồn tại luôn kèm đối chứng: `vie` (chắc chắn có) và `zzz` (chắc chắn không). Nếu đối chứng sai thì
kết quả cho `rad` không đáng tin và script dừng.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.core.ede_alphabet import LETTERS  # noqa: E402
from text_metrics import cer  # noqa: E402

HF = "https://huggingface.co/facebook"
CHECKS = {
    "tts": HF + "/mms-tts-{}/resolve/main/config.json",
    "asr": HF + "/mms-1b-all/resolve/main/adapter.{}.safetensors",
}
CANDIDATES = ("bdq", "cmo-script_latin", "ace", "vie")
OUT = ROOT / "data" / "interim" / "phase0_tts"

# Câu lấy nguyên văn từ slide (video, giây), không phải do LLM đặt ra.
SENTENCES = (
    ("Si anăn ih?", "jUUY2JoBVtw@73"),
    ("Kâo êpa êa m'ai", "dGpDS-SZzjs@600"),
    ("Kâo čiăng huă êsei", "dGpDS-SZzjs@600"),
    ("Hriê ti anei hŏ", "gzHXnbMRCfo@250"),
    ("Mni lač jăk kơ jih jang", "YDq-98IXpM0@720"),
)
# Chữ mô hình không có. bdq: giả thuyết là bản Kinh Thánh Ba Na viết bằng dấu trăng kết hợp (b̆ c̆ n̆).
REWRITE = {
    "bdq": {"ƀ": "b̆", "č": "c̆", "ñ": "n̆"},
    "cmo-script_latin": {"č": "ch", "ñ": "nh", "w": "u"},
}


def exists(url: str) -> bool:
    """File có tải được không (chỉ đọc vài byte)."""
    request = urllib.request.Request(url, headers={"Range": "bytes=0-10"})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            return r.status in (200, 206)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):  # Hugging Face trả 401 cho repo không tồn tại
            return False
        raise


def availability(lang: str, probe=exists) -> dict[str, bool]:
    """{'tts': ..., 'asr': ...} cho một mã ngôn ngữ; ném lỗi nếu đối chứng sai."""
    result = {}
    for kind, url in CHECKS.items():
        if not probe(url.format("vie")) or probe(url.format("zzz")):
            raise RuntimeError(f"Đối chứng {kind} sai, không kết luận được")
        result[kind] = probe(url.format(lang))
    return result


def rewrite(text: str, lang: str) -> str:
    """Chuẩn bị chữ Ê Đê cho tokenizer của mô hình."""
    text = unicodedata.normalize("NFC", text).lower()
    for a, b in REWRITE.get(lang, {}).items():
        text = text.replace(a, b)
    return text


def missing_letters(vocab: dict[str, int]) -> list[str]:
    """Các chữ Ê Đê mà bộ ký tự mô hình không viết được (tính cả dấu trăng kết hợp)."""
    return [g for g in LETTERS if any(c not in vocab for c in g)]


def romanize(text: str) -> str:
    """Bỏ dấu, giữ a–z."""
    text = text.lower().replace("đ", "d").replace("ƀ", "b")
    return re.sub("[^a-z]", "", unicodedata.normalize("NFD", text))


def synth() -> dict:
    """Sinh 5 câu bằng từng ứng viên; CER (chữ bỏ dấu) của mô hình căn chữ MMS nghe lại, trung bình 3 seed.

    Chỉ là tín hiệu thô để loại mô hình hỏng: chấm không dấu, không đo được thanh điệu, độ dài, hay tự nhiên.
    """
    import numpy as np
    import soundfile as sf
    import torch
    from transformers import AutoFeatureExtractor, AutoTokenizer, VitsModel, Wav2Vec2ForCTC

    repo = "MahmoudAshraf/mms-300m-1130-forced-aligner"
    asr, extractor = Wav2Vec2ForCTC.from_pretrained(repo).eval(), AutoFeatureExtractor.from_pretrained(repo)
    with urllib.request.urlopen(f"https://huggingface.co/{repo}/resolve/main/vocab.json", timeout=60) as r:
        symbols = {i: c for c, i in json.load(r).items()}

    def hear(wave) -> str:
        with torch.inference_mode():
            ids = asr(extractor(wave, sampling_rate=16000, return_tensors="pt").input_values).logits[0].argmax(-1)
        out = [symbols[int(i)] for i in torch.unique_consecutive(ids)]
        return "".join(c for c in out if len(c) == 1 and c.isalpha())

    OUT.mkdir(parents=True, exist_ok=True)
    result = {}
    jobs = [(c, c, [s for s, _ in SENTENCES]) for c in CANDIDATES]
    # Mức sàn của phép đo: TTS tiếng Việt đọc câu tiếng Việt.
    jobs.append(("control_vie", "vie", ["xin chào các bạn", "tôi muốn uống nước", "bạn tên là gì", "cảm ơn anh chị"]))
    for name, lang, sentences in jobs:
        model = VitsModel.from_pretrained(f"facebook/mms-tts-{lang}").eval()
        tokenizer = AutoTokenizer.from_pretrained(f"facebook/mms-tts-{lang}")
        scores, heard = [], []
        for i, text in enumerate(sentences):
            for seed in range(3):
                torch.manual_seed(seed)
                with torch.inference_mode():
                    wave = model(**tokenizer(rewrite(text, lang), return_tensors="pt")).waveform[0].numpy()
                guess = hear(wave)
                scores.append(cer(romanize(text), guess))
                if seed == 0:
                    sf.write(OUT / f"{name}_{i + 1}.wav", np.clip(wave, -1, 1), 16000)
                    heard.append(f"{text} -> {guess}")
        result[name] = {"proxy_cer": round(float(np.mean(scores)), 3), "heard": heard}
    return result


def main() -> None:
    """Chạy kiểm tra, in và lưu docs/phase0_mms.json."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synth", action="store_true")
    args = parser.parse_args()
    report: dict = {"rad": availability("rad"), "candidates": {}}
    for lang in CANDIDATES:
        with urllib.request.urlopen(f"{HF}/mms-tts-{lang}/resolve/main/vocab.json", timeout=60) as r:
            report["candidates"][lang] = {"missing_letters": missing_letters(json.load(r))}
    if args.synth:
        report["synth"] = synth()
    text = json.dumps(report, ensure_ascii=False, indent=1)
    (ROOT / "docs" / "phase0_mms.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
