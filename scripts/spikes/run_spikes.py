"""STEP 00 Windows 설치 스파이크 실행기.

각 후보 라이브러리를 독립 venv(Python 3.12)에 설치하고, 설치 시간·스모크 실행 시간·최대 RSS·
venv 크기를 측정해 docs/spikes/results.json 에 기록한다.

사용: uv run --python 3.12 --with psutil scripts/spikes/run_spikes.py [이름 ...]
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
ENVS = ROOT / ".spike-envs"
WORK = ROOT / ".spike-work"
OUT = ROOT / "docs" / "spikes" / "results.json"
SMOKE = Path(__file__).resolve().parent

TORCH_CPU = "https://download.pytorch.org/whl/cpu"

# 이름 → (설치 단계 목록, 스모크 스크립트)
SPIKES: dict[str, tuple[list[list[str]], str]] = {
    "pypdf": ([["pypdf", "fpdf2"]], "smoke_pypdf.py"),
    "kiwi": ([["kiwipiepy"]], "smoke_kiwi.py"),
    "lancedb": ([["lancedb", "numpy", "pyarrow"]], "smoke_lancedb.py"),
    "sentence_transformers": (
        [["torch", "--index-url", TORCH_CPU], ["sentence-transformers"]],
        "smoke_st.py",
    ),
    "onnx_embed": ([["onnxruntime", "tokenizers", "huggingface_hub", "numpy"]], "smoke_onnx.py"),
    "docling": ([["docling", "fpdf2"]], "smoke_docling.py"),
    "core_backend": (
        [["fastapi", "pydantic", "sqlalchemy", "alembic", "psycopg[binary]", "argon2-cffi", "httpx"]],
        "smoke_core.py",
    ),
}


def dir_size(p: Path) -> int:
    total = 0
    for dp, _, files in os.walk(p):
        for f in files:
            try:
                total += (Path(dp) / f).stat().st_size
            except OSError:
                pass
    return total


def run_measured(cmd: list[str], cwd: Path, timeout: int = 3600) -> dict:
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace")
    ps = psutil.Process(proc.pid)
    peak = 0
    while proc.poll() is None:
        try:
            rss = ps.memory_info().rss + sum(c.memory_info().rss for c in ps.children(recursive=True))
            peak = max(peak, rss)
        except psutil.Error:
            pass
        if time.perf_counter() - t0 > timeout:
            proc.kill()
            break
        time.sleep(0.2)
    out, err = proc.communicate()
    return {
        "returncode": proc.returncode,
        "seconds": round(time.perf_counter() - t0, 1),
        "peak_rss_mb": round(peak / 2**20, 1),
        "stdout": out[-4000:],
        "stderr": err[-4000:],
    }


def run_spike(name: str) -> dict:
    steps, smoke = SPIKES[name]
    env = ENVS / name
    if env.exists():
        shutil.rmtree(env)
    rec: dict = {"name": name, "install_steps": []}
    r = run_measured(["uv", "venv", "--python", "3.12", str(env)], ROOT)
    if r["returncode"] != 0:
        rec["status"] = "venv 실패"
        rec["error"] = r["stderr"]
        return rec
    py = env / "Scripts" / "python.exe"
    t_install = 0.0
    for pkgs in steps:
        r = run_measured(["uv", "pip", "install", "--python", str(py), *pkgs], ROOT)
        t_install += r["seconds"]
        rec["install_steps"].append({"pkgs": pkgs, "seconds": r["seconds"], "returncode": r["returncode"]})
        if r["returncode"] != 0:
            rec["status"] = "설치 실패"
            rec["error"] = r["stderr"]
            return rec
    rec["install_seconds"] = round(t_install, 1)
    rec["venv_mb"] = round(dir_size(env) / 2**20, 1)
    freeze = subprocess.run(["uv", "pip", "freeze", "--python", str(py)], capture_output=True, text=True)
    rec["freeze"] = freeze.stdout.splitlines()
    WORK.mkdir(exist_ok=True)
    r = run_measured([str(py), str(SMOKE / smoke), str(WORK)], ROOT)
    rec["smoke_seconds"] = r["seconds"]
    rec["smoke_peak_rss_mb"] = r["peak_rss_mb"]
    rec["smoke_returncode"] = r["returncode"]
    try:
        rec["smoke_result"] = json.loads(r["stdout"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        rec["smoke_result"] = None
        rec["smoke_stdout"] = r["stdout"]
    if r["returncode"] != 0:
        rec["status"] = "스모크 실패"
        rec["error"] = r["stderr"]
    else:
        rec["status"] = "통과"
    return rec


def main() -> None:
    names = sys.argv[1:] or list(SPIKES)
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"spikes": {}}
    data["machine"] = {
        "os": platform.platform(),
        "cpu_count": os.cpu_count(),
        "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
        "python": "3.12 (uv venv)",
    }
    for n in names:
        print(f"== {n}", flush=True)
        rec = run_spike(n)
        rec["measured_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        data["spikes"][n] = rec
        print(n, rec.get("status"), rec.get("install_seconds"), rec.get("smoke_seconds"), flush=True)
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
