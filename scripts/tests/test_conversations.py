"""Test bộ 1.000 câu hội thoại tiếng Việt và việc giữ riêng 200 câu kiểm tra. Không cần mạng."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_daily  # noqa: E402
import collect_tatoeba  # noqa: E402
from build_daily import CONV_DIR, TEST_FILE, read_sentences, sentence_key, split_conversations  # noqa: E402

TRAIN_SENTENCES = read_sentences(CONV_DIR / "cau_can_dich.txt")
TEST_SENTENCES = read_sentences(CONV_DIR / TEST_FILE)


def topics(name: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    topic = ""
    for line in (CONV_DIR / name).read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            topic = line[3:]
            counts[topic] = 0
        elif line.strip() and not line.startswith("#"):
            counts[topic] += 1
    return counts


def test_one_thousand_unique_sentences():
    assert (len(TRAIN_SENTENCES), len(TEST_SENTENCES)) == (800, 200)
    assert len({sentence_key(s) for s in TRAIN_SENTENCES + TEST_SENTENCES}) == 1000


def test_twenty_topics_of_fifty():
    train, test = topics("cau_can_dich.txt"), topics(TEST_FILE)
    assert len(train) == 20 and train.keys() == test.keys()
    assert {train[t] + test[t] for t in train} == {50}


def test_sentences_are_short():
    assert [s for s in TRAIN_SENTENCES + TEST_SENTENCES if not 3 <= len(s.split()) <= 15] == []


def test_ambiguous_sentences_are_listed_with_meaning():
    with (CONV_DIR / "cau_dong_am.tsv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src, delimiter="\t"))
    files = {"can_dich": set(TRAIN_SENTENCES), "kiem_tra": set(TEST_SENTENCES)}
    assert len({r["cau"] for r in rows}) >= 100
    assert all(r["nghia_trong_cau"] and r["cau"] in files[r["tap"]] for r in rows)


def test_held_out_sentences_only_go_to_test():
    rows = [{"vi": s, "ede": "x"} for s in TRAIN_SENTENCES + TEST_SENTENCES]
    splits = split_conversations(rows, {sentence_key(s) for s in TEST_SENTENCES})
    held = set(TEST_SENTENCES)
    assert held <= {r["vi"] for r in splits["test"]}
    assert not held & {r["vi"] for r in splits["train"] + splits["dev"]}
    assert splits["train"] and splits["dev"]


def test_build_keeps_held_out_sentence_out_of_train(tmp_path, monkeypatch):
    """Kể cả khi bộ dữ liệu gốc có sẵn câu tiếng Việt đó, chỉ khác dấu câu."""
    base, conv, out = tmp_path / "base", tmp_path / "conv", tmp_path / "out"
    base.mkdir()
    conv.mkdir()
    rows = [{"vi": "nhà anh ở đâu", "ede": "a", "source": "dict_example"}, {"vi": "con voi", "ede": "b", "source": "dict_word"}]
    (base / "train.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (conv / TEST_FILE).write_text("# ghi chú\nNhà anh ở đâu?\n", encoding="utf-8")
    (conv / "dich.tsv").write_text("vi\tede\nNhà anh ở đâu?\tc\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", "--base", str(base), "--out", str(out), "--conv-dir", str(conv)])
    build_daily.main()
    assert [r["vi"] for r in build_daily.read_jsonl(out / "train.jsonl")] == ["con voi"]
    assert [r["ede"] for r in build_daily.read_jsonl(out / "test_hoithoai.jsonl")] == ["c"]


@pytest.mark.parametrize("text", ["Nhà anh ở đâu?", " nhà  anh ở đâu ", "NHÀ ANH Ở ĐÂU!"])
def test_sentence_key_ignores_case_and_punctuation(text):
    assert sentence_key(text) == "nhà anh ở đâu"


def test_extra_sentences_are_everyday_unique_and_new():
    with collect_tatoeba.OUTPUT.open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src, delimiter="\t"))
    keys = {sentence_key(r["cau"]) for r in rows}
    assert len(rows) == len(keys) > 15_000
    assert not keys & {sentence_key(s) for s in TRAIN_SENTENCES + TEST_SENTENCES}
    assert [r for r in rows if not (collect_tatoeba.is_everyday(r["cau"]) and r["ma_tatoeba"] and r["nguoi_viet"])] == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Nhà anh ở đâu?", True), ("Tôi sống ở Đà Nẵng.", True), ("Tôi gặp Mary hôm qua.", False), ("Đi thôi!", False),
     ("Tôi có 3 con mèo.", False), ("Nó bị giết rồi.", False), ("Hello my friend.", False)],
)
def test_is_everyday(text, expected):
    assert collect_tatoeba.is_everyday(text) is expected


def test_select_skips_taken_rare_and_near_duplicates():
    long = "Hôm nay tôi đi chợ mua rau với mẹ {}."
    texts = [long.format("nhé"), long.format("rồi"), "Tôi đi chợ.", "Tom đi chợ."]
    rows = [(str(i), t, "a") for i, t in enumerate(texts * 3 + ["hôm nay tôi đi chợ mua rau với mẹ nhé rồi"] * 3)]
    kept = [r["cau"] for r in collect_tatoeba.select(rows, {"tôi đi chợ"})]
    assert len(kept) == 1 and kept[0] in texts[:2]
