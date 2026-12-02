"""회귀: DB 커밋은 응답을 보내기 전에 끝나야 한다.

FastAPI 0.118+에서 yield 의존성의 종료 코드는 기본적으로 응답 *뒤에* 실행돼, 클라이언트가 201을 받은 직후
다음 요청에서 데이터를 못 보거나(경쟁), 커밋이 실패해도 성공으로 보이는 문제가 있었다(CI E2E 간헐 실패).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from rag_studio.api.deps import db_session
from rag_studio.app import create_app
from rag_studio.settings import Settings


@pytest.fixture
def app(tmp_path: Path, migrated_url: str):
    return create_app(
        Settings(data_dir=tmp_path / "d", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )


def test_commit_failure_is_reported_not_201(app, monkeypatch: pytest.MonkeyPatch):
    def boom(self: Session) -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(Session, "commit", boom)
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/api/v1/projects", json={"name": "커밋 실패"})
    assert r.status_code >= 500  # 커밋 전에 응답했다면 201이 나갔을 것


def test_every_route_uses_function_scoped_session(app):
    def walk(dep):
        yield dep
        for d in dep.dependencies:
            yield from walk(d)

    bad = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for d in walk(route.dependant):
            if d.call is db_session and getattr(d, "scope", None) != "function":
                bad.append(route.path)
    assert bad == []
