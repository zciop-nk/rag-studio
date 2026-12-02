"""STEP14 접근 제어·실제 DB·운영 경계 테스트(실계정 호출 없음)."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from rag_studio.api import owner_auth
from rag_studio.application import deployment
from rag_studio.settings import Mode
from rag_studio.storage.db import Database


@pytest.fixture
def protected(migrated_url: str, monkeypatch: pytest.MonkeyPatch):
    import importlib

    argon = importlib.import_module("argon2")
    password = "fixture" + "-owner"
    monkeypatch.setenv("OWNER_PASSWORD_HASH", argon.PasswordHasher().hash(password))
    app = FastAPI()
    app.state.settings = SimpleNamespace(mode=Mode.VERCEL)
    app.state.db = Database(migrated_url)
    owner_auth.install(app)

    @app.get("/api/v1/projects")
    def projects():
        return {"data": ["private"]}

    @app.post("/api/v1/projects")
    def create():
        return {"data": True}

    return TestClient(app, base_url="https://studio.test"), password


def test_owner_gate_and_csrf(protected):
    client, password = protected
    headers = {"Origin": "https://studio.test"}
    assert client.get("/api/v1/projects").status_code == 401
    assert client.post("/api/v1/auth/session", json={"password": password}).status_code == 403
    login = client.post("/api/v1/auth/session", json={"password": password}, headers=headers)
    assert login.status_code == 200
    cookie = login.headers.get_list("set-cookie")
    assert any("HttpOnly" in c and "Secure" in c and "SameSite=strict" in c for c in cookie)
    assert client.get("/api/v1/projects").json()["data"] == ["private"]
    assert client.post("/api/v1/projects", headers=headers).status_code == 403
    headers["X-CSRF-Token"] = client.cookies[owner_auth.CSRF]
    assert client.post("/api/v1/projects", headers=headers).status_code == 200
    assert client.post("/api/v1/projects", headers={**headers, "X-Rag-Read-Only": "1"}).status_code == 403
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/projects").status_code == 401


def test_five_failures_lock_even_correct_password(protected):
    client, password = protected
    headers = {"Origin": "https://studio.test"}
    for _ in range(4):
        assert client.post("/api/v1/auth/session", json={"password": "wrong"}, headers=headers).status_code == 401
    assert client.post("/api/v1/auth/session", json={"password": "wrong"}, headers=headers).status_code == 423
    assert client.post("/api/v1/auth/session", json={"password": password}, headers=headers).status_code == 423


@pytest.mark.parametrize(("used", "expected"), [(None, "unmeasured"), (69, "normal"), (70, "caution"), (90, "critical")])
def test_usage_threshold(used, expected):
    assert deployment.warning(used, 100) == expected


def test_postgres_backup_hash(migrated_url: str, tmp_path: Path):
    from rag_studio.storage.files import LocalFileStore

    db = Database(migrated_url)
    if db.dialect != "postgresql":
        pytest.skip("PostgreSQL 일관된 트랜잭션 백업")
    store = LocalFileStore(tmp_path)
    info = deployment.dump(db, store)
    assert deployment.sha(store.get("system", info["path"])) == info["sha256"]
    assert info["restore_verified"] is False
