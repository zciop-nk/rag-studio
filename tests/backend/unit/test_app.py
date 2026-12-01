"""FastAPI 셸: health·system info·오류 응답 계약·CLI 마이그레이션."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.cli import main as cli_main
from rag_studio.domain.schemas import ErrorResponse
from rag_studio.settings import Settings


@pytest.fixture
def client(tmp_path: Path, migrated_url: str) -> TestClient:
    return TestClient(create_app(Settings(data_dir=tmp_path, database_url=migrated_url, static_dir=tmp_path / "none")))


def test_health(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["data"]["ok"] is True
    assert r.headers["X-Request-ID"].startswith("req_")


def test_request_id_passthrough(client: TestClient):
    r = client.get("/api/v1/health", headers={"X-Request-ID": "req_given"})
    assert r.headers["X-Request-ID"] == "req_given"


def test_system_info(client: TestClient):
    d = client.get("/api/v1/system/info").json()["data"]
    assert d["schema_version"] == 1 and d["mode"] == "local"


def test_unknown_route_uses_error_contract(client: TestClient):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    err = ErrorResponse.model_validate(r.json())
    assert err.error.code == "NOT_FOUND" and err.error.request_id == r.headers["X-Request-ID"]


def test_spa_fallback_serves_index(tmp_path: Path, migrated_url: str):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>RAG Studio</title>", encoding="utf-8")
    c = TestClient(create_app(Settings(data_dir=tmp_path, database_url=migrated_url, static_dir=dist)))
    assert "RAG Studio" in c.get("/projects/prj_a").text
    assert c.get("/api/v1/health").status_code == 200
    miss = c.get("/api/v1/nope")  # 빌드된 화면이 있어도 API 404는 JSON 오류 계약
    assert miss.status_code == 404 and ErrorResponse.model_validate(miss.json()).error.code == "NOT_FOUND"
    assert c.get("/../pyproject.toml").status_code in (200, 404)
    assert "hatchling" not in c.get("/..%2F..%2Fpyproject.toml").text


def test_cli_migrate_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setenv("RAG_STUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    cli_main(["--migrate-only"])
    assert (tmp_path / "data" / "app.db").exists()
    assert "마이그레이션 완료" in capsys.readouterr().out
