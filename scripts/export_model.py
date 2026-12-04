"""Chép mô hình dịch đã train vào models/ để commit bằng Git LFS.

    python scripts/export_model.py runs/ede2vi/best models/ede2vi

Trọng số lưu ở float16 (2,4 GB còn 1,2 GB) vì GitHub miễn phí chỉ nhận file dưới 2 GB. Khi chạy, translate.py đổi lại float32.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import torch
from safetensors import safe_open
from safetensors.torch import save_file

FILES = ("config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json")


def export(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    tensors = {}
    with safe_open(source / "model.safetensors", "pt") as f:
        for name in f.keys():  # noqa: SIM118 - safe_open không phải dict
            t = f.get_tensor(name)
            tensors[name] = t.to(torch.float16) if t.is_floating_point() else t.clone()
            if not torch.isfinite(tensors[name]).all():
                sys.exit(f"LỖI: {name} vượt khoảng float16.")
    save_file(tensors, target / "model.safetensors", metadata={"format": "pt"})
    for name in FILES:
        if (source / name).exists():
            shutil.copyfile(source / name, target / name)
    config = json.loads((target / "config.json").read_text(encoding="utf-8"))
    config["dtype"] = "float16"
    (target / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    results = source.parent / "test_results.json"
    if results.exists():
        (target / "eval").mkdir(exist_ok=True)
        shutil.copyfile(results, target / "eval" / "test_results.json")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    export(Path(sys.argv[1]), Path(sys.argv[2]))
