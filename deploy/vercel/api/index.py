"""Vercel ASGI 진입점: 로컬 모드로 폴백하지 않는다."""

from pathlib import Path

from rag_studio.app import create_app
from rag_studio.settings import Mode, Settings

app = create_app(Settings.from_env(mode=Mode.VERCEL, data_dir=Path("/tmp/rag-studio"), run_worker=False))
