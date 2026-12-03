"""E2E용 서버: 빈 데이터 폴더(.e2e-data)를 새로 만들고 rag-studio를 띄운다."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".e2e-data"


def main() -> None:
    port = sys.argv[1] if len(sys.argv) > 1 else "8790"
    shutil.rmtree(DATA, ignore_errors=True)
    DATA.mkdir(parents=True)
    import os

    os.environ["RAG_STUDIO_DATA_DIR"] = str(DATA)
    os.environ.pop("DATABASE_URL", None)
    from rag_studio.cli import main as cli

    cli(["--local", "--no-browser", "--port", port])


if __name__ == "__main__":
    main()
