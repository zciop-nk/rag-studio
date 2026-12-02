"""API 공통 의존성."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from ..storage.files import FileStore


def db_session(request: Request) -> Iterator[Session]:
    """요청 세션. 반드시 Depends(db_session, scope="function")로 쓴다 — 커밋이 응답을 보내기 *전에* 끝나야
    클라이언트가 201을 받은 직후의 다음 요청이 그 데이터를 본다(기본 scope="request"는 응답 뒤에 커밋)."""
    with request.app.state.db.session() as s:
        yield s


def file_store(request: Request) -> FileStore | None:
    return request.app.state.files
