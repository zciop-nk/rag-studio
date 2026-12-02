"""소유자 배포용 별도 스테이징 폴더를 만든다. 원본·비밀·모델 파일을 복사하지 않는다."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def prepare(target: Path) -> None:
    if target.exists():
        raise ValueError("아직 존재하지 않는 배포 폴더를 선택하세요")
    target.mkdir(parents=True)
    src = ROOT / "deploy" / "vercel"
    for name in ("vercel.json", "package.json"):
        shutil.copy2(src / name, target / name)
    shutil.copytree(src / "api", target / "api", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(
        ROOT / "backend" / "src" / "rag_studio",
        target / "rag_studio",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        ROOT / "frontend",
        target / "frontend",
        ignore=shutil.ignore_patterns("node_modules", "dist", "test-results", "playwright-report", ".env*"),
    )
    shutil.copytree(ROOT / "design", target / "design")
    shutil.copy2(ROOT / "docs" / "glossary.yaml", target / "rag_studio" / "glossary.yaml")
    locked = subprocess.check_output(
        ["uv", "export", "--locked", "--no-dev", "--no-emit-project", "--no-hashes", "--format", "requirements-txt"],
        cwd=ROOT,
        text=True,
    )
    extra = (src / "requirements-extra.txt").read_text(encoding="utf-8")
    (target / "requirements.txt").write_text(locked + "\n" + extra, encoding="utf-8")
    (target / ".python-version").write_text("3.12\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    prepare(parser.parse_args().target.resolve())
