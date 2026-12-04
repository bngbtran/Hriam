"""Test pipeline dữ liệu giọng nói (scripts/speech_dataset.py). Không cần mạng, không cần EasyOCR.

    python -m pytest scripts/tests
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import speech_dataset as sd  # noqa: E402


def box(y, text, x0=0.3, x1=0.7, h=0.05, conf=0.9):
    return (y, y + h, x0, x1, text, conf)


def test_only_explicit_permission_is_allowed(tmp_path):
    path = tmp_path / "videos.yaml"
    path.write_text("videos:\n- {url: a, permission: true, voice_consent: true}\n- {url: b, permission: false}\n"
                    "- {url: c}\n- {url: d, permission: 'co'}\n", encoding="utf-8")
    allowed, blocked = sd.read_videos(path)
    assert [v["url"] for v in allowed] == ["a"] and [v["url"] for v in blocked] == ["b", "c", "d"]
    assert sd.rights(allowed[0])["consent"] is True and sd.rights({"url": "x"})["consent"] is False


def test_download_stops_when_nothing_is_permitted(tmp_path):
    from types import SimpleNamespace
    path = tmp_path / "videos.yaml"
    path.write_text("videos:\n- {url: b}\n", encoding="utf-8")
    pytest.importorskip("yt_dlp")
    with pytest.raises(SystemExit):
        sd.cmd_download(SimpleNamespace(sources=path))


def test_pick_band_prefers_changing_subtitle_over_static_logo():
    frames = [[box(0.05, "KÊNH ĐẮK LẮK"), box(0.85, f"Câu phụ đề số {i}")] for i in range(5)]
    region = sd.pick_band(frames)
    assert region is not None
    assert region.y0 < 0.85 < 0.9 < region.y1
    assert region.y0 > 0.5  # không chọn dải logo ở trên


def test_pick_band_none_when_text_never_changes():
    assert sd.pick_band([[box(0.85, "Logo cố định")]] * 4) is None


def test_region_parse_and_even_pixels():
    region = sd.Region.parse("0.8,0.95")
    x, y, w, h = region.pixels(1281, 721)
    assert (x, y) == (0, 576) and w % 2 == 0 and h % 2 == 0
    with pytest.raises(argparse.ArgumentTypeError):
        sd.Region.parse("0.8")


def frame_with_text(block: tuple[int, int] | None, h=40, w=320) -> np.ndarray:
    """Khung xám tối, có một khối sáng giả làm chữ phụ đề ở vị trí cho trước."""
    img = np.full((h, w), 30, np.uint8)
    if block:
        img[10:30, block[0]:block[1]] = 255
    return img


def test_find_states_splits_on_change_and_drops_blank():
    fps = 5
    timeline = [None] * 5 + [(20, 200)] * 10 + [(150, 300)] * 10 + [None] * 5
    states = sd.find_states(((i / fps, frame_with_text(b)) for i, b in enumerate(timeline)), fps)
    assert [(round(s, 1), round(e, 1)) for s, e, *_ in states] == [(1.0, 3.0), (3.0, 5.0)]


def slide(n_lines: int, cursor: tuple[int, int] | None = None, h=90, w=160) -> np.ndarray:
    """Slide nền sáng, chữ tối hiện từng dòng (mỗi dòng cao 6 px), có thể có con trỏ chuột nhỏ."""
    img = np.full((h, w), 230, np.uint8)
    for i in range(n_lines):
        img[8 + i * 12: 14 + i * 12, 10:130] = 40
    if cursor:
        img[cursor[0]:cursor[0] + 2, cursor[1]:cursor[1] + 2] = 40
    return img


def test_slide_build_up_detects_each_new_line_and_ignores_cursor():
    fps = 5
    timeline = [slide(1)] * 5 + [slide(1, cursor=(80, 150))] * 5 + [slide(2)] * 5 + [slide(3)] * 5
    states = sd.find_states(((i / fps, f) for i, f in enumerate(timeline)), fps, mode="contrast")
    assert len(states) == 3  # 3 dòng hiện lần lượt; con trỏ chuột không tạo trạng thái mới
    y0, y1, _, _ = states[2][3]
    assert 0.3 < y0 and y1 < 0.5  # vùng chữ mới của trạng thái 3 là dòng thứ 3 (y 32–38 trên 90)


def test_added_box_whole_frame_when_nothing_new():
    mask = np.zeros((10, 10), bool)
    assert sd.added_box(mask, mask) == (0.0, 1.0, 0.0, 1.0)


def test_contrast_mask_sees_dark_text_on_light_background():
    img = np.full((40, 320), 220, np.uint8)
    img[10:30, 50:150] = 60
    assert sd.text_mask(img, 200, mode="contrast").mean() > 0.1
    assert sd.text_mask(img, 200, mode="bright").mean() > 0.5  # chế độ bright coi cả nền là chữ


def test_merge_cues_joins_flicker_and_keeps_best_ocr():
    cues = [sd.Cue(0.0, 2.0, "Xin chào bà con", 0.6), sd.Cue(2.2, 4.0, "Xin chào bà con.", 0.9),
            sd.Cue(4.2, 6.0, "Hôm nay trời mưa", 0.8), sd.Cue(6.1, 7.0, "", 0.0)]
    merged = sd.merge_cues(cues)
    assert [(c.start, c.end, c.text) for c in merged] == [(0.0, 4.0, "Xin chào bà con."), (4.2, 6.0, "Hôm nay trời mưa")]


def test_join_utterances_respects_punctuation_gap_and_length():
    cues = [sd.Cue(0, 2, "Hôm nay", 0.9), sd.Cue(2.2, 4, "trời mưa to.", 0.8), sd.Cue(4.1, 6, "Bà con", 0.9),
            sd.Cue(7.0, 8, "chú ý.", 0.9)]
    out = sd.join_utterances(cues, max_gap=0.35, max_dur=15)
    assert [c.text for c in out] == ["Hôm nay trời mưa to.", "Bà con", "chú ý."]
    assert out[0].conf == 0.8


def speechy_energy(spans, total=10.0, hop=0.01):
    """Năng lượng giả: 100 khi im lặng, 5000 trong các khoảng có tiếng nói."""
    energy = np.full(int(total / hop), 100.0)
    for a, b in spans:
        energy[int(a / hop):int(b / hop)] = 5000.0
    return energy


def test_refine_moves_cut_into_silence():
    energy = speechy_energy([(1.0, 2.0)])
    assert 0.75 <= sd.refine(energy, 0.9) < 1.0  # mốc 0.9 nằm trong im lặng: giữ trong vùng im lặng
    assert not 1.0 <= sd.refine(energy, 1.1) <= 2.0  # mốc rơi vào giữa tiếng nói: dời ra chỗ im lặng


def test_split_by_silence_groups_syllables_into_utterances():
    energy = speechy_energy([(1.0, 1.3), (1.5, 1.9), (3.0, 3.4), (6.0, 6.1)])
    chunks = sd.split_by_silence(energy, 0.0, 10.0, threshold=1000)
    assert chunks == [(0.9, 2.0), (2.9, 3.5)]  # 1.0–1.9 gộp, 3.0–3.4 riêng, 6.0–6.1 quá ngắn nên bỏ


def test_plan_segments_marks_split_clips_as_unaligned():
    energy = speechy_energy([(0.5, 1.5), (2.0, 3.0), (5.0, 6.0), (8.0, 9.0)], total=12)
    cues = [sd.Cue(0.5, 3.0, "ngắn", 0.9), sd.Cue(5.0, 9.0, "dài", 0.9)]
    plans = sd.plan_segments(cues, energy, 12.0, max_dur=3.0)
    assert [(c.text, aligned) for _, _, c, aligned in plans] == [("ngắn", True), ("dài", False), ("dài", False)]
    assert all(b <= c for (_, b, *_), (c, *_) in zip(plans, plans[1:]))  # không chồng nhau


def row(i, text, start, duration=2.0, video="v1", conf=0.9, aligned=True):
    return {"id": f"{video}_{i}", "video_id": video, "start": start, "end": start + duration, "duration": duration,
            "ocr_text": text, "new_text": text, "ocr_conf": conf, "aligned": aligned}


def test_label_rows_dedupes_same_recording_but_keeps_new_reading():
    prints = {"v1_0": np.sin(np.linspace(0, 6, 64)), "v2_0": np.sin(np.linspace(0, 6, 64)),
              "v2_1": np.cos(np.linspace(0, 9, 64))}
    rows = [row(0, "Xin chào bà con", 0), row(0, "Xin chào bà con.", 0, video="v2"),
            row(1, "Xin chào bà con", 30, video="v2")]
    out = sd.label_rows(rows, lambda r: prints[r["id"]])
    assert [r["status"] for r in out] == ["ok", "duplicate", "ok"]
    assert out[1]["dup_of"] == "v1_0"


def test_label_rows_statuses_and_groups():
    rows = [row(0, "a b c", 0, duration=0.5), row(1, "câu đọc rõ", 1, conf=0.2), row(2, "đoạn tách", 4, aligned=False),
            row(3, "câu ổn định", 20)]
    out = sd.label_rows(rows, lambda r: np.zeros(64), min_dur=1.0)
    assert [r["status"] for r in out] == ["too_short", "low_conf", "needs_transcript", "ok"]
    assert out[2]["group"] != out[3]["group"]  # cách nhau > 8 giây: sang khối mới


def ocr_box(x, y, text, h=20, w=60):
    return ([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], text, 0.9)


def test_group_lines_orders_boxes_into_lines():
    results = [ocr_box(200, 52, "Mưa"), ocr_box(10, 50, "Hjan :"), ocr_box(10, 100, "Adiê hjan :"),
               ocr_box(200, 98, "Trời mưa")]
    assert sd.group_lines(results) == ["Hjan : Mưa", "Adiê hjan : Trời mưa"]


def test_new_lines_and_mark_new_follow_slide_build_up():
    cues = [sd.Cue(0, 2, "", 0.9, lines=["Từ vựng", "Hjan : Mưa"]),
            sd.Cue(2.1, 5, "", 0.9, lines=["Từ vựng", "Hjan : Mưa", "Adiê hjan : Trời mưa"]),
            sd.Cue(9, 10, "", 0.9, lines=["Từ vựng", "Hjan : Mưa"])]
    assert [c.new for c in sd.mark_new(cues)] == ["Từ vựng / Hjan : Mưa", "Adiê hjan : Trời mưa",
                                                  "Từ vựng / Hjan : Mưa"]  # cách 4 giây: slide mới


@pytest.mark.parametrize("token,lang", [("bạn", "vi"), ("Mình", "vi"), ("kĕč", "ede"), ("ƀăng", "ede"),
                                        ("ñu", "ede"), ("dơ̆ng", "ede"), ("ăn", ""), ("mâo", ""), ("con", "")])
def test_token_lang(token, lang):
    assert sd.token_lang(token) == lang


@pytest.mark.parametrize("line,pair", [
    ("- Hjan : Mưa", ("Hjan", "Mưa")),
    ("3. Si anăn ih? Bạn tên gì?", ("Si anăn ih?", "Bạn tên gì?")),
    ("Hjan bhbŭk Mưa bụi", ("Hjan bhbŭk", "Mưa bụi")),
    ("Kăn ƀơ̆ng mnơ̆ng", ("Kăn ƀơ̆ng mnơ̆ng", "")),
    ("Con Kiến Hdăm", ("Hdăm", "Con Kiến")),  # thẻ chữ cái: nghĩa tiếng Việt đứng trước
    ("Ê ê Nước Êa", ("Êa", "Ê ê Nước")),
    ("Ana đung Cây dừa", ("Ana đung", "Cây dừa")),
    ("Hla kyâo Lá cây", ("Hla kyâo", "Lá cây")),
    ("Lớp học", ("", "Lớp học")),
])
def test_split_pair(line, pair):
    assert sd.split_pair(line) == pair


def test_ede_vocab_restores_breve_and_keeps_known_words():
    from collections import Counter
    vocab = sd.EdeVocab(Counter({"kĕč": 3, "pĭt": 5, "pit": 1, "hjan": 9, "ñu": 50, "čôñ": 4}))
    assert vocab.fix_word("Con") == "Con"  # cần thêm 3 dấu: không phải lỗi OCR, giữ nguyên
    assert vocab.fix_word("Kềc") == "Kĕč"
    assert vocab.fix_word("Pĩt,") == "Pĭt,"  # dấu ngã OCR đọc ra thường là dấu trăng
    assert vocab.fix_word("hjan") == "hjan"
    assert vocab.fix_word("Xyz") == "Xyz"  # không có trong kho: giữ nguyên
    assert vocab.fix("Hjan ñu") == "Hjan ñu"


def test_crops_and_states_on_generated_video(tmp_path):
    """Dựng video 6 giây: 2 câu 'phụ đề' sáng ở đáy khung, giữa là khoảng trống; đọc lại bằng iter_crops."""
    ffmpeg = sd.ffmpeg_exe()
    w, h, fps = 320, 240, 10
    frames = []
    for i in range(6 * fps):
        img = np.full((h, w), 40, np.uint8)
        if 1 * fps <= i < 3 * fps:
            img[200:220, 40:200] = 255
        elif 4 * fps <= i < 5 * fps:
            img[200:220, 120:300] = 255
        frames.append(img)
    video = tmp_path / "v.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}",
                    "-r", str(fps), "-i", "-", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(video)],
                   input=b"".join(f.tobytes() for f in frames), check=True)
    meta = sd.probe(video)
    assert (meta["width"], meta["height"]) == (w, h) and abs(meta["duration"] - 6) < 0.2
    states = sd.find_states(sd.iter_crops(video, sd.Region(0.75, 1.0), 5), 5)
    spans = [(round(s, 1), round(e, 1)) for s, e, *_ in states]
    assert len(spans) == 2
    assert abs(spans[0][0] - 1) <= 0.2 and abs(spans[0][1] - 3) <= 0.2
    assert abs(spans[1][0] - 4) <= 0.2 and abs(spans[1][1] - 5) <= 0.2


def test_words_without_vowel_are_flagged_and_answer_markers_removed():
    import slide_text
    assert all(sd.lost_vowel(w) for w in ("m", "Dm")) and not any(sd.lost_vowel(w) for w in ("mŏ", "m'ai", "!"))
    assert slide_text.tidy("A. Kđul kngan") == "Kđul kngan" and slide_text.tidy("Adiê") == "Adiê"
