"""API 공통 의존성."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from ..storage.files import FileStore


def db_session(request: Request) -> Iterator[Session]:
    with request.app.state.db.session() as s:
        yield s


def file_store(request: Request) -> FileStore | None:
    return request.app.state.files
