"""공통 fixture. TEST_DATABASE_URL이 있으면 그 DB(CI의 Postgres)로, 없으면 임시 SQLite로 테스트한다."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from rag_studio.storage.migrate import downgrade, upgrade


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'app.db').as_posix()}"


@pytest.fixture
def migrated_url(db_url: str) -> Iterator[str]:
    upgrade(db_url)
    yield db_url
    downgrade(db_url)
