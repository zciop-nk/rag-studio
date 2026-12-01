"""rag_runtime 의존성 경계(ADR 0011): Studio 전용 모듈을 import하면 실패."""

from __future__ import annotations

import ast
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[3] / "backend" / "src" / "rag_studio" / "runtime"
FORBIDDEN = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "alembic",
    "psycopg",
    "uvicorn",
    "rag_studio.api",
    "rag_studio.storage",
    "rag_studio.app",
    "rag_studio.cli",
)


def imports_of(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            prefix = "rag_studio." if node.level >= 2 else ""
            names.append(prefix + node.module)
    return names


def violations(root: Path) -> list[str]:
    out = []
    for f in root.rglob("*.py"):
        for name in imports_of(f):
            if any(name == b or name.startswith(b + ".") for b in FORBIDDEN):
                out.append(f"{f.name}: {name}")
    return out


def test_runtime_has_no_studio_imports():
    assert RUNTIME.is_dir()
    assert violations(RUNTIME) == []


def test_boundary_check_catches_violation(tmp_path: Path):
    (tmp_path / "bad.py").write_text("import sqlalchemy\nfrom fastapi import FastAPI\n", encoding="utf-8")
    assert len(violations(tmp_path)) == 2
