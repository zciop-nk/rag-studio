"""STEP 02 프로젝트·설정 API: CRUD, 격리, 멱등성, 보관·휴지통, 샘플, 개요, 예산, 설정."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.domain.schemas import ErrorResponse
from rag_studio.settings import Settings
from rag_studio.storage.db import Project, UsageRecord


@pytest.fixture
def app(tmp_path: Path, migrated_url: str):
    return create_app(Settings(data_dir=tmp_path / "data", database_url=migrated_url, static_dir=tmp_path / "none"))


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


def make(client: TestClient, name: str = "규정 RAG", **kw) -> dict:
    r = client.post("/api/v1/projects", json={"name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def err(r) -> str:
    return ErrorResponse.model_validate(r.json()).error.code


# ---------------------------------------------------------------- 생성·이름 검증 (G02 QA)


def test_create_and_get(client: TestClient, tmp_path: Path):
    p = make(client, modes=["build", "evaluate"], language="mixed")
    assert p["id"].startswith("prj_") and p["status"] == "active" and p["budget_limit"] == 0
    assert client.get(f"/api/v1/projects/{p['id']}").json()["data"]["modes"] == ["build", "evaluate"]
    assert (tmp_path / "data" / "projects" / p["id"] / "project.json").exists()


@pytest.mark.parametrize("name", ["", "   ", "x" * 201, "a/b", "..\\x", "a:b", "탭\t문자", ".."])
def test_invalid_names_rejected(client: TestClient, name: str):
    r = client.post("/api/v1/projects", json={"name": name})
    assert r.status_code == 422
    assert client.get("/api/v1/projects").json()["data"] == []


def test_emoji_and_max_length_ok(client: TestClient):
    assert make(client, "논문 검색 실험 🔬")["name"] == "논문 검색 실험 🔬"
    assert len(make(client, "가" * 200)["name"]) == 200


def test_duplicate_name_allowed_with_warning(client: TestClient):
    make(client, "같은 이름")
    chk = client.get("/api/v1/projects:check-name", params={"name": " 같은 이름 "}).json()["data"]
    assert chk["valid"] and chk["duplicate"] and "번호가 붙어요" in chk["message"]
    make(client, "같은 이름")
    bad = client.get("/api/v1/projects:check-name", params={"name": "a|b"}).json()["data"]
    assert not bad["valid"]


def test_idempotency_key_creates_once(client: TestClient):
    h = {"Idempotency-Key": "k-123"}
    r1 = client.post("/api/v1/projects", json={"name": "한 번만"}, headers=h)
    r2 = client.post("/api/v1/projects", json={"name": "한 번만"}, headers=h)
    assert r1.status_code == r2.status_code == 201
    assert r1.json() == r2.json() and r2.headers.get("Idempotent-Replay") == "true"
    assert len(client.get("/api/v1/projects").json()["data"]) == 1


# ---------------------------------------------------------------- 격리 (STEP 02 완료 조건)


def test_project_isolation(client: TestClient, app):
    a, b = make(client, "A"), make(client, "B")
    files = app.state.files
    files.put(a["id"], "sources/규정.pdf", b"A")
    files.put(b["id"], "sources/규정.pdf", b"B")
    assert files.get(a["id"], "sources/규정.pdf") == b"A"
    client.patch(f"/api/v1/projects/{a['id']}", json={"settings": {"embed_model": "e5-small"}})
    client.patch(f"/api/v1/projects/{b['id']}", json={"settings": {"embed_model": "bge-m3"}})
    assert client.get(f"/api/v1/projects/{a['id']}").json()["data"]["settings"]["embed_model"] == "e5-small"
    assert client.get(f"/api/v1/projects/{b['id']}").json()["data"]["settings"]["embed_model"] == "bge-m3"
    for path in ("/api/v1/projects/prj_nothere", "/api/v1/projects/prj_nothere/overview"):
        r = client.get(path)
        assert r.status_code == 404 and err(r) == "NOT_FOUND"


# ---------------------------------------------------------------- 보관·휴지통·복제 (G01·P20 QA)


def test_archive_hides_and_restores(client: TestClient):
    p = make(client)
    client.post(f"/api/v1/projects/{p['id']}:archive")
    assert client.get("/api/v1/projects").json()["data"] == []
    assert len(client.get("/api/v1/projects", params={"include_archived": True}).json()["data"]) == 1
    assert client.post(f"/api/v1/projects/{p['id']}:unarchive").json()["data"]["status"] == "active"


def test_delete_requires_confirm_and_restores_within_30_days(client: TestClient, app):
    p = make(client, "논문 검색 실험")
    assert client.delete(f"/api/v1/projects/{p['id']}", params={"confirm": "wrong"}).status_code == 422
    r = client.delete(f"/api/v1/projects/{p['id']}", params={"confirm": p["id"]})
    assert r.json()["data"]["restorable_days"] == 30
    assert client.get(f"/api/v1/projects/{p['id']}").status_code == 404
    assert [x["id"] for x in client.get("/api/v1/trash/projects").json()["data"]] == [p["id"]]
    assert client.post(f"/api/v1/projects/{p['id']}:restore").json()["data"]["status"] == "active"
    client.delete(f"/api/v1/projects/{p['id']}", params={"confirm": p["id"]})
    with app.state.db.session() as s:
        s.get(Project, p["id"]).deleted_at = datetime.now(UTC) - timedelta(days=31)
    r = client.post(f"/api/v1/projects/{p['id']}:restore")
    assert r.status_code == 410 and err(r) == "TRASH_EXPIRED"


def test_duplicate_copies_settings_not_sources(client: TestClient, app):
    p = make(client, "원본")
    app.state.files.put(p["id"], "sources/a.md", b"secret source")
    client.patch(f"/api/v1/projects/{p['id']}", json={"settings": {"chunk": 800, "api_secret": "x"}})
    c = client.post(f"/api/v1/projects/{p['id']}:duplicate").json()["data"]
    assert c["name"] == "원본 사본" and c["settings"] == {"chunk": 800}
    assert app.state.files.list(c["id"], "sources/") == []


# ---------------------------------------------------------------- 샘플·개요 (G01-E·P01)


def test_sample_project(client: TestClient, app):
    p = client.post("/api/v1/projects:sample").json()["data"]
    assert p["is_sample"] is True
    assert len(app.state.files.list(p["id"], "sources/")) == 6
    ov = client.get(f"/api/v1/projects/{p['id']}/overview").json()["data"]
    assert ov["source_count"] == 6 and ov["next_action"]["kind"] == "review_sources"
    jobs.run_pending(app.state.db, app.state.files)
    ov = client.get(f"/api/v1/projects/{p['id']}/overview").json()["data"]
    assert ov["source_count"] == 6 and ov["next_action"]["kind"] == "create_snapshot"
    assert ov["stages"][0] == {"key": "sources", "label": "자료", "status": "done", "detail": "6개"}


def test_overview_without_sources(client: TestClient):
    p = make(client)
    ov = client.get(f"/api/v1/projects/{p['id']}/overview").json()["data"]
    assert ov["next_action"]["kind"] == "add_sources"
    assert ov["next_action"]["href"] == f"/projects/{p['id']}/sources"
    assert ov["change_summary"].startswith("기준 평가를 실행하면")


def test_list_search_and_sort(client: TestClient):
    make(client, "나 프로젝트")
    make(client, "가 프로젝트")
    names = [p["name"] for p in client.get("/api/v1/projects", params={"sort": "name"}).json()["data"]]
    assert names == ["가 프로젝트", "나 프로젝트"]
    assert len(client.get("/api/v1/projects", params={"q": "가"}).json()["data"]) == 1


# ---------------------------------------------------------------- 예산 (P20·ST06)


def test_project_budget_cannot_exceed_app(client: TestClient):
    r = client.post("/api/v1/projects", json={"name": "x", "budget_limit": 1000})
    assert r.status_code == 422 and err(r) == "BUDGET_EXCEEDS_APP"
    client.patch("/api/v1/settings/budget", json={"app_limit": 5000})
    p = make(client, budget_limit=1000)
    r = client.patch("/api/v1/settings/budget", json={"app_limit": 500})
    assert r.status_code == 409 and err(r) == "BUDGET_BELOW_PROJECT_LIMITS"
    assert client.patch(f"/api/v1/projects/{p['id']}", json={"budget_limit": 6000}).status_code == 422


# ---------------------------------------------------------------- 설정 (ST01·ST06·ST09)


def test_settings_defaults_and_patch(client: TestClient):
    g = client.get("/api/v1/settings/general").json()["data"]
    assert g["ui_language"] == "ko" and g["theme"] == "light"
    assert client.patch("/api/v1/settings/general", json={"theme": "dark"}).json()["data"]["theme"] == "dark"
    assert client.get("/api/v1/settings/general").json()["data"]["theme"] == "dark"
    assert client.patch("/api/v1/settings/general", json={"theme": "neon"}).status_code == 422
    assert client.get("/api/v1/settings/unknown").status_code == 404
    b = client.get("/api/v1/settings/budget").json()["data"]
    assert b["app_limit"] == 0


def test_security_settings(client: TestClient):
    sec = client.get("/api/v1/settings/security").json()["data"]
    assert sec["external_transfer"] == "block" and sec["bind"] == "127.0.0.1:8765" and sec["bind_editable"] is False
    ok = client.patch("/api/v1/settings/security", json={"url_allowlist": ["API.Example.com", "api.example.com"]})
    assert ok.json()["data"]["url_allowlist"] == ["api.example.com"]
    for bad in (["http://x.com"], ["localhost"], ["a.internal"], ["x.com/path"]):
        assert client.patch("/api/v1/settings/security", json={"url_allowlist": bad}).status_code == 422
    assert client.patch("/api/v1/settings/security", json={"bind": "0.0.0.0:80"}).json()["data"].get("bind") is None


def test_usage_summary(client: TestClient, app):
    empty = client.get("/api/v1/usage").json()["data"]
    assert empty["total_cost_est"] == 0 and empty["calls"] == 0 and empty["app_limit"] == 0
    p = make(client)
    with app.state.db.session() as s:
        s.add(UsageRecord(project_id=p["id"], provider="openai", model="m", tokens_in=10, tokens_out=5, cost_est=12.5))
        s.add(UsageRecord(project_id=p["id"], provider="openai", model="m", tokens_in=1, tokens_out=1, cost_est=None))
    u = client.get("/api/v1/usage").json()["data"]
    assert u["total_cost_est"] == 12.5 and u["calls"] == 2 and u["unpriced_calls"] == 1
    assert client.get("/api/v1/usage", params={"month": "2026-13"}).status_code == 422
