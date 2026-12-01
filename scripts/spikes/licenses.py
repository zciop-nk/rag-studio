"""스파이크 venv에 설치된 패키지의 라이선스 메타데이터와 LICENSE 원문 첫 줄을 모은다.

사용: uv run --no-project --python 3.12 --with huggingface_hub scripts/spikes/licenses.py
결과: docs/spikes/licenses.json
"""

from __future__ import annotations

import json
import re
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENVS = ROOT / ".spike-envs"
OUT = ROOT / "docs" / "spikes" / "licenses.json"

# 기획안에서 라이선스 확인을 요구한 핵심 패키지
KEY = {
    "pypdf", "kiwipiepy", "kiwipiepy-model", "lancedb", "sentence-transformers", "torch", "transformers",
    "onnxruntime", "tokenizers", "huggingface-hub", "docling", "docling-core", "docling-parse",
    "docling-ibm-models", "easyocr", "rapidocr", "rapidocr-onnxruntime", "fastapi", "pydantic", "sqlalchemy",
    "alembic", "psycopg", "psycopg-binary", "argon2-cffi", "httpx", "numpy", "pyarrow", "fpdf2",
}
MODELS = ["intfloat/multilingual-e5-small", "Xenova/multilingual-e5-small", "BAAI/bge-m3",
          "BAAI/bge-reranker-v2-m3", "ds4sd/docling-models"]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def first_line(path: Path) -> str:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip():
            return line.strip()[:120]
    return ""


def scan() -> dict:
    pkgs: dict[str, dict] = {}
    for env in sorted(ENVS.glob("*")):
        for di in (env / "Lib" / "site-packages").glob("*.dist-info"):
            meta = Parser().parsestr((di / "METADATA").read_text(encoding="utf-8", errors="replace"))
            name = norm(meta.get("Name", di.name))
            if name not in KEY or name in pkgs:
                continue
            classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if "License" in c]
            files = [p for p in di.rglob("*") if p.is_file() and re.match(r"(LICEN[CS]E|COPYING|NOTICE)", p.name, re.I)]
            pkgs[name] = {
                "version": meta.get("Version"),
                "license_expression": meta.get("License-Expression"),
                "license_field": (meta.get("License") or "")[:120] or None,
                "classifiers": classifiers,
                "license_files": {p.name: first_line(p) for p in files},
                "env": env.name,
            }
    return pkgs


def models() -> dict:
    try:
        from huggingface_hub import model_info
    except ImportError:
        return {}
    out = {}
    for m in MODELS:
        try:
            info = model_info(m)
            card = info.card_data.to_dict() if info.card_data else {}
            out[m] = {"license": card.get("license"), "sha": info.sha}
        except Exception as e:  # noqa: BLE001 — 네트워크 실패도 기록
            out[m] = {"error": type(e).__name__}
    return out


if __name__ == "__main__":
    data = {"packages": scan(), "models": models()}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)
