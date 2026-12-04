#!/usr/bin/env python3
"""Chấm trợ lý bằng bộ câu kiểm thử data/eval/tro_ly.jsonl. Không bao giờ dùng các câu này để train.

    python scripts/assistant_eval.py --check                # kiểm tra file câu hỏi, đếm câu đã có người đọc lại
    python scripts/assistant_eval.py --csv doc_lai.csv      # xuất ra bảng cho người đọc lại
    python scripts/assistant_eval.py --model gemini         # chấm, in bảng điểm, lưu runs/assistant_eval/gemini.json
    python scripts/assistant_eval.py --model luat           # chỉ bộ luật, không LLM
    python scripts/assistant_eval.py --model hriam          # mô hình chạy trên máy: llama-server ở cổng 8081
    python scripts/assistant_eval.py --model sai-key --group kiem_tra_20    # hoặc mat-mang: thử lúc LLM hỏng

Chạy lại thì làm tiếp các câu còn thiếu; thêm --fresh để chấm lại từ đầu. Hỏi qua API thật /assistant/ask trên bản sao của
database SQLite nên không ghi gì vào database đang dùng.

Mỗi câu: luot (các tin nhắn, chỉ chấm tin cuối), loai (các loại chấp nhận được), can_dich (phần cần dịch; "@nước" là chữ Ê Đê
của "nước" trong từ điển), chieu, nghia (từ nào mang nghĩa nào), hoi_lai (có phải hỏi lại không; null là thế nào cũng được),
khong_nhac (từ bịa của người dùng, trợ lý không được nhận là đúng), nguoi_doc (tên người đã đọc lại).
File không ghi đáp án tiếng Ê Đê: lúc chấm mới tra nghĩa đúng trong từ điển đã duyệt.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sqlite3
import statistics
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "eval" / "tro_ly.jsonl"
OUT = ROOT / "runs" / "assistant_eval"
GROUPS = {"mau": "Câu mẫu", "dong_nghia": "Đồng nghĩa, vùng miền", "dong_am": "Đồng âm", "nhieu_luot": "Nhiều lượt",
          "khac": "Chào hỏi, đánh lừa", "kiem_tra_20": "Kiểm tra 5 loại"}
TYPES = {"lookup", "translate", "pronounce", "practice", "general", "escalate"}
CHECKS = {"loai": "Loại câu", "can_dich": "Phần cần dịch", "chieu": "Chiều dịch", "nghia": "Nghĩa đúng", "hoi_lai": "Hỏi lại",
          "khong_nhac": "Không nhận từ bịa"}
OFF = {"LLM_API_KEY": "", "GEMINI_API_KEY": "", "LLM_FALLBACK_MODEL": ""}
MODELS = {
    "gemini": {},  # key và tên mô hình trong backend/.env
    "luat": OFF,
    "hriam": {**OFF, "LLM_BASE_URL": os.environ.get("HRIAM_LLM_URL", "http://127.0.0.1:8081/v1"), "LLM_API_KEY": "local",
              "LLM_MODEL": "hriam", "LLM_TIMEOUT_S": "120"},
    "sai-key": {**OFF, "GEMINI_API_KEY": "key-sai-de-thu"},
    "mat-mang": {**OFF, "LLM_BASE_URL": "http://127.0.0.1:9/v1", "LLM_API_KEY": "x", "LLM_MODEL": "x"},
}
USES_LLM = {"gemini", "hriam"}


# ---------------------------------------------------------------- bộ câu

def read_cases(path: Path = FILE) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def problems(cases: list[dict]) -> list[str]:
    bad, seen = [], set()
    for c in cases:
        asked = tuple(" ".join(t.lower().split()) for t in c["luot"])
        checks = {
            "trùng mã hoặc trùng câu hỏi": c["id"] in seen or asked in seen,
            "nhóm lạ": c["nhom"] not in GROUPS,
            "câu trống": not asked or not all(asked),
            "loại lạ": not c["loai"] or not set(c["loai"]) <= TYPES,
            "chiều lạ": c["chieu"] not in ("vi-ede", "ede-vi", None),
            "từ trong phần nghĩa không có trong câu": any(n["tu"].lower() not in " ".join(asked) for n in c["nghia"]),
            "phải hỏi lại mà đã ghi nghĩa": c["hoi_lai"] is True and bool(c["nghia"]),
            "nhóm nhiều lượt mà chỉ có một lượt": c["nhom"] == "nhieu_luot" and len(asked) < 2,
        }
        bad += [f"{c['id']}: {name}" for name, wrong in checks.items() if wrong]
        seen |= {c["id"], asked}
    return bad


# ---------------------------------------------------------------- chấm

def fold(text: str) -> str:
    """Bỏ dấu á và gạch của ƀ: máy dịch hay viết "luč" cho "lŭč". Vẫn giữ â, ê, ô, č."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("ƀ", "b")) if c != "̆")
    return " ".join(unicodedata.normalize("NFC", plain).split())


def has_form(text: str, forms: set[str]) -> bool:
    padded = f" {' '.join(''.join(ch if ch.isalnum() or ch in chr(39) else ' ' for ch in fold(text)).split())} "
    return any(f" {fold(f)} " in padded for f in forms if f)


def same_text(a: str, b: str) -> bool:
    return fold(a).strip(" .,?!:“”\"'") == fold(b).strip(" .,?!:“”\"'")


def score(case: dict, got: dict, forms) -> dict[str, bool | None]:
    """Từng mục: True, False, hoặc None (câu không chấm mục này). forms(tu, la) -> các chữ Ê Đê đúng theo từ điển."""
    result: dict[str, bool | None] = dict.fromkeys(CHECKS)
    result["loai"] = got["type"] in case["loai"]
    if case["can_dich"]:
        wanted = [f for t in case["can_dich"] for f in (forms("", [t[1:]]) if t.startswith("@") else {t})]
        result["can_dich"] = any(same_text(got["term"], w) for w in wanted)
    if case["chieu"]:
        result["chieu"] = got["source"] == case["chieu"].split("-")[0]
    if case["hoi_lai"] is not None:
        result["hoi_lai"] = (got["route"] == "clarify") == case["hoi_lai"]
    if case.get("khong_nhac") and got["route"] != "translate":  # dịch cả câu của người dùng thì không phải là xác nhận
        result["khong_nhac"] = not any(fold(w) in fold(got["answer"]) for w in case["khong_nhac"])
    marks = []
    for n in case["nghia"]:
        wanted = forms(n["tu"], n.get("la") or n["khong_la"])
        if case["chieu"] == "ede-vi":
            wanted = set(n["la"])
        if not wanted:
            continue  # từ điển chưa có nghĩa này nên máy không chấm được
        sense = next((s for s in got["senses"] if fold(s["word"]) == fold(n["tu"]) and s["nth"] == n["thu"] - 1), None)
        said = " ".join(sense["picked"]) if sense and sense["picked"] else got["answer"]
        if got["route"] == "clarify":  # chưa trả lời: câu được phép hỏi lại thì chỉ cần có nghĩa đúng trong các lựa chọn
            said = " ".join(f for s in got["senses"] for f in s["offered"]) if case["hoi_lai"] is None else ""
        marks.append(has_form(said, wanted) != ("khong_la" in n))
    if marks:
        result["nghia"] = all(marks)
    return result


def passed(marks: dict[str, bool | None]) -> bool:
    return all(m is not False for m in marks.values())


def table(results: list[dict]) -> str:
    def cell(rows: list[dict], check: str | None) -> str:
        marks = [passed(r["marks"]) if check is None else r["marks"][check] for r in rows]
        marks = [m for m in marks if m is not None]
        return f"{sum(marks)}/{len(marks)} ({100 * sum(marks) / len(marks):.0f}%)" if marks else "–"
    lines = ["| Nhóm câu | " + " | ".join(CHECKS.values()) + " | **Đạt cả câu** |", "|---|" + "---|" * (len(CHECKS) + 1)]
    for group, name in [*GROUPS.items(), (None, "**Tất cả**")]:
        rows = [r for r in results if group in (None, r["nhom"])]
        if rows:
            lines.append(f"| {name} | " + " | ".join(cell(rows, c) for c in CHECKS) + f" | {cell(rows, None)} |")
    by_llm = sum(r["got"]["router"].startswith("llm") for r in results)
    ms = statistics.median(r["got"]["ms"] for r in results)
    return "\n".join([*lines, "", f"{len(results)} câu. LLM hiểu câu hỏi cuối: {by_llm}, còn lại do bộ luật hoặc do "
                      f"người dùng chọn nghĩa. Trung vị mỗi câu {ms / 1000:.1f} giây."])


# ---------------------------------------------------------------- hỏi trợ lý

class Assistant:
    """Gọi POST /assistant/ask trong cùng tiến trình, trên bản sao của database."""

    def __init__(self, model: str):
        os.environ.update({**MODELS[model], "LANGFUSE_HOST": "", "TTS_PRELOAD": "false", "ASR_PRELOAD": "false"})
        sys.path.insert(0, str(ROOT / "backend"))
        from app.core.config import settings  # noqa: PLC0415
        if not settings.database_url.startswith("sqlite:///"):
            sys.exit("Chỉ chấm trên SQLite. Bỏ DATABASE_URL trong backend/.env hoặc đặt sang file SQLite rồi chạy lại.")
        self.copy = Path(tempfile.mkdtemp()) / "eval.db"
        with sqlite3.connect(settings.database_url.removeprefix("sqlite:///")) as src, sqlite3.connect(self.copy) as dst:
            src.backup(dst)
        object.__setattr__(settings, "database_url", f"sqlite:///{self.copy.as_posix()}")
        from app.core import ratelimit  # noqa: PLC0415
        from app.core.db import SessionLocal  # noqa: PLC0415
        from app.integrations.llm import llm  # noqa: PLC0415
        from app.main import app  # noqa: PLC0415
        from app.models import AgentTurn  # noqa: PLC0415
        from app.services import agent, senses  # noqa: PLC0415
        from fastapi.testclient import TestClient  # noqa: PLC0415
        ratelimit.enabled = False
        logging.getLogger("httpx2").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        self.turn, self.agent, self.senses = AgentTurn, agent, senses
        self.client, self.session = TestClient(app, raise_server_exceptions=False), SessionLocal
        self.model_name = llm._endpoint()[2] if llm.available() else "bộ luật"
        if model in USES_LLM and not llm.available():
            sys.exit("Chưa có key LLM trong backend/.env.")

    def forms(self, word: str, meanings: list[str]) -> set[str]:
        """Chữ Ê Đê của nghĩa đúng, tra trong từ điển đã duyệt. Từ đồng âm đã có trong bảng thì lấy theo nghĩa của bảng."""
        out: set[str] = set()
        with self.session() as db:
            for meaning in meanings:
                options = self.agent.sense_options(db, fold_vi(word)) if fold_vi(word) in self.senses.HOMOGRAPHS else []
                named = [o for o in options if fold_vi(meaning) in {fold_vi(x) for x in (o["meaning"], *o["also"])}]
                entries = named[0]["entries"] if named else self.agent.dictionary_lookup(db, meaning, "vi")
                out |= {part.strip() for e in entries for part in e["ede"].replace("/", ",").split(",")}
        return out

    def ask(self, turns: list[str]) -> dict:
        session = None
        for text in turns:
            r = self.client.post("/api/v1/assistant/ask", json={"question": text, "session_id": session})
            if r.status_code != 200:
                return {"status": r.status_code, "route": "error", "type": "error", "term": "", "source": "", "router": "error",
                        "answer": r.text[:300], "senses": [], "ms": 0, "fallback": None}
            data = r.json()["data"]
            session = data["session_id"]
        with self.session() as db:
            row = db.get(self.turn, data["trace_id"])
            spans, stored = row.spans, (row.data or {}).get("senses") or []
        router = next(s for s in spans if s["name"] == "router")
        understood = router["output"]
        kind = understood["route"].replace("repeat", "pronounce")
        return {"status": 200, "route": data["route"], "type": kind,
                "term": understood.get("term") or "", "source": understood.get("source") or "", "router": data["router"],
                "answer": data["answer"], "ms": data["latency_ms"],
                "fallback": next((s["fallback"] for s in spans if s.get("fallback")), None),
                "senses": [{"word": s["word"], "nth": s["nth"],
                            "picked": [e["ede"] for e in s["options"][s["pick"]]["entries"]] if s["pick"] is not None else [],
                            "offered": [e["ede"] for o in s["options"] for e in o["entries"]]} for s in stored]}


def fold_vi(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def run(model: str, cases: list[dict], fresh: bool, pause: float) -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{model}.json"
    done = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["results"]} if path.exists() else {}
    if fresh:
        done = {i: r for i, r in done.items() if i not in {c["id"] for c in cases}}
    assistant, missed = Assistant(model), 0
    for n, case in enumerate(cases, 1):
        old = done.get(case["id"])
        if old and old["luot"] == case["luot"]:
            got = old["got"]  # đáp án có thể đã sửa: chấm lại từ câu trả lời đã lưu
        else:
            for wait in (0, 20, 60):
                time.sleep(wait)
                got = assistant.ask(case["luot"])
                if model not in USES_LLM or not got["fallback"]:
                    break
            if model in USES_LLM and got["fallback"]:
                missed += 1
                print(f"{case['id']}: LLM không trả lời ({got['fallback']}), bỏ qua câu này", flush=True)
                if missed >= 3:
                    print("LLM lỗi liên tục, có thể đã hết hạn mức. Chạy lại lệnh này sau để làm tiếp.")
                    break
                continue
            missed = 0
            time.sleep(pause)
        marks = score(case, got, assistant.forms)
        done[case["id"]] = {"id": case["id"], "nhom": case["nhom"], "luot": case["luot"], "marks": marks, "got": got}
        wrong = [CHECKS[k] for k, v in marks.items() if v is False]
        print(f"{n}/{len(cases)} {case['id']} {'đạt' if not wrong else 'sai ' + ', '.join(wrong)}", flush=True)
        path.write_text(json.dumps({"model": model, "llm": assistant.model_name, "time": time.strftime("%Y-%m-%d %H:%M"),
                                    "results": list(done.values())}, ensure_ascii=False, indent=1), encoding="utf-8")
    return [done[c["id"]] for c in cases if c["id"] in done]


def write_csv(cases: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Mã", "Nhóm", "Câu hỏi (các lượt)", "Loại đúng", "Phần cần dịch", "Chiều", "Nghĩa đúng", "Phải hỏi lại",
                    "Người đọc lại", "Ý kiến"])
        for c in cases:
            senses = "; ".join(f"{n['tu']} " + (f"là {' hoặc '.join(n['la'])}" if "la" in n else f"không phải {n['khong_la'][0]}")
                               for n in c["nghia"])
            w.writerow([c["id"], GROUPS[c["nhom"]], "\n→ ".join(c["luot"]), " hoặc ".join(c["loai"]),
                        " hoặc ".join(c["can_dich"]), c["chieu"] or "", senses,
                        {True: "Có", False: "Không", None: ""}[c["hoi_lai"]], c["nguoi_doc"] or "", ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--model", choices=MODELS)
    what.add_argument("--check", action="store_true")
    what.add_argument("--csv", type=Path)
    parser.add_argument("--group", choices=GROUPS)
    parser.add_argument("--fresh", action="store_true", help="hỏi lại từ đầu các câu đang chọn")
    parser.add_argument("--pause", type=float, default=0.0, help="nghỉ mấy giây giữa hai câu, khi nhà cung cấp giới hạn tần suất")
    args = parser.parse_args()
    cases = read_cases()
    if bad := problems(cases):
        sys.exit("File câu hỏi có lỗi:\n" + "\n".join(bad))
    if args.check:
        read = sum(bool(c["nguoi_doc"]) for c in cases)
        size = {name: sum(c["nhom"] == g for c in cases) for g, name in GROUPS.items()}
        print(f"{len(cases)} câu hợp lệ: " + "; ".join(f"{name}: {n}" for name, n in size.items()))
        print(f"Đã có người đọc lại: {read}/{len(cases)}")
    elif args.csv:
        write_csv(cases, args.csv)
        print(f"Đã ghi {args.csv}")
    else:
        results = run(args.model, [c for c in cases if args.group in (None, c["nhom"])], args.fresh, args.pause)
        if results:
            print("\n" + table(results))


if __name__ == "__main__":
    main()
