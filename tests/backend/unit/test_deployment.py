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


@pytest.mark.parametrize(
    ("used", "expected"), [(None, "unmeasured"), (69, "normal"), (70, "caution"), (90, "critical")]
)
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


def test_mobile_session_remains_read_only(protected):
    client, password = protected
    headers = {"Origin": "https://studio.test", "User-Agent": "iPhone"}
    assert client.post("/api/v1/auth/session", json={"password": password}, headers=headers).status_code == 200
    headers = {"Origin": "https://studio.test", "X-CSRF-Token": client.cookies[owner_auth.CSRF]}
    assert client.get("/api/v1/auth/status").json()["data"]["read_only"] is True
    assert client.post("/api/v1/projects", headers=headers).status_code == 403


def test_expired_upload_cleanup_preserves_live_and_completed(migrated_url: str, tmp_path: Path):
    from rag_studio.storage.db import AppSetting
    from rag_studio.storage.files import LocalFileStore

    db = Database(migrated_url)
    store = LocalFileStore(tmp_path)
    expired, live, completed = ("up_" + x * 32 for x in "abc")
    with db.session() as s:
        s.add_all(
            [
                AppSetting(section=expired, value={"expires": 100}),
                AppSetting(section=live, value={"expires": 2000}),
                AppSetting(section=completed, value={"expires": 100, "result": {"project_id": "prj_fixture"}}),
            ]
        )
    for ticket in (expired, live, completed):
        store.put("system", f"imports/{ticket}.rsproj", b"fixture")
    assert deployment.clean_uploads(db, store, current=1000) == 2
    assert store.exists("system", f"imports/{live}.rsproj")
    assert not store.exists("system", f"imports/{expired}.rsproj")
    assert not store.exists("system", f"imports/{completed}.rsproj")
    with db.session() as s:
        assert s.get(AppSetting, expired) is None
        assert s.get(AppSetting, live) is not None
        assert s.get(AppSetting, completed) is not None


def test_backup_failed_verification_preserves_previous(migrated_url: str, tmp_path: Path, monkeypatch):
    import json

    from rag_studio.storage.files import LocalFileStore

    db = Database(migrated_url)
    if db.dialect != "postgresql":
        pytest.skip("PostgreSQL 백업 재시도")
    store = LocalFileStore(tmp_path)
    previous = deployment.dump(db, store)
    original_get = store.get

    def corrupt_new(pid, rel):
        if rel.endswith(".json.gz") and rel != previous["path"]:
            return b"corrupt"
        return original_get(pid, rel)

    monkeypatch.setattr(store, "get", corrupt_new)
    with pytest.raises(ValueError, match="해시 불일치"):
        deployment.dump(db, store)
    assert json.loads(original_get("system", "backups/latest.json")) == previous
    assert deployment.sha(original_get("system", previous["path"])) == previous["sha256"]
    assert [p for p in store.list("system", "backups/") if p.endswith(".json.gz")] == [previous["path"]]


def test_remote_unsupported_ingest_does_not_write(migrated_url: str, tmp_path: Path):
    from rag_studio.application import projects, sources
    from rag_studio.errors import DomainError
    from rag_studio.storage.files import LocalFileStore

    db = Database(migrated_url, remote=True)
    store = LocalFileStore(tmp_path)
    with db.session() as s:
        with pytest.raises(DomainError) as err:
            sources.upload_many(s, store, "prj_fixture", [("test.txt", b"fixture")])
        assert err.value.code == "REMOTE_LOCAL_REQUIRED"
        with pytest.raises(DomainError) as err:
            projects.create_sample(s, store)
        assert err.value.code == "REMOTE_LOCAL_REQUIRED"
    assert not (tmp_path / "projects").exists()


def test_backup_retention_keeps_three_verified_generations(migrated_url: str, tmp_path: Path):
    from rag_studio.storage.files import LocalFileStore

    db = Database(migrated_url)
    if db.dialect != "postgresql":
        pytest.skip("PostgreSQL 백업 세대 보관")
    store = LocalFileStore(tmp_path)
    history = [deployment.dump(db, store) for _ in range(4)]
    assert history[-1]["generations"] == [item["path"] for item in reversed(history[1:])]
    assert not store.exists("system", history[0]["path"])
    for item in history[1:]:
        assert deployment.sha(store.get("system", item["path"])) == item["sha256"]
