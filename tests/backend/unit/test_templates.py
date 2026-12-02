"""STEP13 템플릿 복사·순환/포트 검증·실행 명세 계약."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rag_studio.app import create_app
from rag_studio.application import jobs, pipelines, templates
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime.nodes import validate_spec
from rag_studio.settings import Settings


@pytest.fixture
def app(tmp_path: Path, migrated_url: str):
    return create_app(Settings(data_dir=tmp_path, database_url=migrated_url, static_dir=tmp_path, run_worker=False))


@pytest.fixture
def client(app):
    return TestClient(app)


def data(r):
    assert r.is_success, r.text
    return r.json()["data"]


def project(client, name="새 프로젝트", **extra):
    return data(client.post("/api/v1/projects", json={"name": name, **extra}))["id"]


def draft(client, pid):
    return data(client.get(f"/api/v1/projects/{pid}/pipelines/default/draft"))


def test_default_copy_and_existing_project_unchanged(client):
    assert data(client.get("/api/v1/templates/default"))["template_id"] == "builtin-bm25"
    a = project(client)
    old = draft(client, a)
    assert not any(n["type"] == "index.dense" for n in old["spec"]["nodes"])
    assert data(client.patch("/api/v1/templates/default", json={"template_id": "builtin-hybrid"})) == {
        "template_id": "builtin-hybrid"
    }
    b = project(client, "새 기본값")
    assert any(n["type"] == "index.dense" for n in draft(client, b)["spec"]["nodes"])
    assert draft(client, a) == old
    c = project(client, "명시적 선택", template_id="builtin-bm25")
    assert draft(client, c)["config_hash"] == old["config_hash"]
    assert client.post("/api/v1/projects", json={"name": "없는 템플릿", "template_id": "missing"}).status_code == 404
    assert len(data(client.get("/api/v1/projects"))) == 3


def test_template_export_import_hash_roundtrip_and_copy(client, app):
    pid = project(client, template_id="builtin-hybrid")
    base = f"/api/v1/projects/{pid}"
    data(client.post(base + "/sources", files={"files": ("문서.txt", "연차 휴가 15일".encode())}))
    jobs.run_pending(app.state.db, app.state.files)
    data(client.post(base + "/snapshots", json={}))
    jobs.run_pending(app.state.db, app.state.files)
    sid = data(client.get(base + "/snapshots"))[0]["id"]
    original = draft(client, pid)
    spec = original["spec"]
    spec["nodes"][0]["params"]["snapshot_id"] = sid
    spec["nodes"][2]["params"]["embedder"] = "hash"
    data(client.put(base + "/pipelines/default/draft", json=spec, headers={"If-Match": str(original["etag"])}))
    v = data(client.post(base + "/pipelines/default/versions", json={}))
    t = data(client.post(base + "/templates", json={"name": "재사용 구성", "purpose": "검증", "version_id": v["id"]}))
    assert t["warnings"] and t["spec"]["nodes"][0]["params"]["snapshot_id"] == ""
    assert t["recorded_metrics"] is None
    exported = data(client.get(f"/api/v1/templates/{t['id']}/export"))
    imported = data(client.post("/api/v1/templates:import", json=exported))
    assert imported["config_hash"] == t["config_hash"]
    assert imported["spec"] == t["spec"]
    assert t["id"] in [x["id"] for x in data(client.get("/api/v1/templates"))]
    new = project(client, "사본", template_id=imported["id"])
    assert draft(client, new)["config_hash"] == t["config_hash"]
    for path in ("sources", "snapshots", "datasets", "evaluations", "indexes"):
        assert data(client.get(f"/api/v1/projects/{new}/{path}")) == []
    assert (
        client.post(
            f"/api/v1/projects/{new}/templates", json={"name": "타 프로젝트 버전", "version_id": v["id"]}
        ).status_code
        == 404
    )
    assert draft(client, pid)["spec"]["nodes"][0]["params"]["snapshot_id"] == sid
    # 새 프로젝트에서도 실제 색인·질의가 가능하다.
    other = f"/api/v1/projects/{new}"
    data(client.post(other + "/sources", files={"files": ("새.txt", "연차 휴가 20일".encode())}))
    jobs.run_pending(app.state.db, app.state.files)
    data(client.post(other + "/snapshots", json={}))
    jobs.run_pending(app.state.db, app.state.files)
    data(client.post(other + "/indexes", json={}))
    jobs.run_pending(app.state.db, app.state.files)
    result = data(client.post(other + "/pipelines/default:dry-run", json={"question": "연차 휴가"}))
    assert result["status"] == "ok"
    assert "20일" in result["stages"][-1]["candidates"][0]["text"]


def test_apply_preserves_active_version_and_rejects_stale_etag(client):
    pid = project(client)
    base = f"/api/v1/projects/{pid}"
    v = data(client.post(base + "/pipelines/default/versions", json={}))
    data(client.post(base + f"/pipelines/default/versions/{v['id']}:activate"))
    before = draft(client, pid)
    body = {"project_id": pid, "etag": before["etag"], "confirm": True}
    out = data(client.post("/api/v1/templates/builtin-hybrid:apply", json=body))
    assert out["active_version_id"] == v["id"]
    assert out["etag"] == before["etag"] + 1
    assert out["config_hash"] != before["config_hash"]
    assert client.post("/api/v1/templates/builtin-bm25:apply", json=body).status_code == 409
    assert client.post("/api/v1/templates/builtin-bm25:apply", json={**body, "confirm": False}).status_code == 422
    versions = data(client.get(base + "/pipelines/default/versions"))
    assert len(versions) == 1 and versions[0]["config_hash"] == before["config_hash"]


def test_graph_rejects_cycles_ports_and_duplicates(client):
    pid = project(client)
    base = f"/api/v1/projects/{pid}/pipelines/default"
    spec = pipelines.guided_template("hash")
    cycle = copy.deepcopy(spec)
    cycle["nodes"] += [
        {"id": "r1", "type": "expand.parent", "params": {}},
        {"id": "r2", "type": "expand.parent", "params": {}},
    ]
    cycle["lanes"]["online"] += ["r1", "r2"]
    cycle["edges"] += [["fuse", "r1"], ["r1", "r2"], ["r2", "r1"]]
    with pytest.raises(ValidationError, match="순환"):
        PipelineSpec.model_validate(cycle)
    assert client.post(base + ":validate", json=cycle).status_code == 422
    assert client.put(base + "/draft", json=cycle).status_code == 422
    invalid = copy.deepcopy(spec)
    invalid["edges"].append(["src", "fuse"])
    issues = data(client.post(base + ":validate", json=invalid))["issues"]
    assert any(i["code"] == "PORT_MISMATCH" for i in issues)
    multiple = copy.deepcopy(spec)
    multiple["nodes"].append({"id": "q2", "type": "query.expand", "params": {}})
    multiple["lanes"]["online"].append("q2")
    multiple["edges"] += [["q", "q2"], ["q2", "bm25"]]
    assert "PORT_MULTIPLE" in {i["code"] for i in validate_spec(PipelineSpec.model_validate(multiple))}
    ambiguous = copy.deepcopy(spec)
    ambiguous["nodes"] = [n for n in ambiguous["nodes"] if n["id"] != "fuse"]
    ambiguous["edges"] = [e for e in ambiguous["edges"] if "fuse" not in e]
    ambiguous["lanes"]["online"].remove("fuse")
    assert "OUTPUT_MULTIPLE" in {i["code"] for i in validate_spec(PipelineSpec.model_validate(ambiguous))}
    dup = copy.deepcopy(spec)
    dup["edges"].append(dup["edges"][0])
    assert client.put(base + "/draft", json=dup).status_code == 422
    assert client.post("/api/v1/templates:import", json={"name": "순환", "spec": cycle}).status_code == 422


def test_portable_strips_document_and_provider_references():
    spec = pipelines.guided_template("hash")
    spec["nodes"][0]["params"]["snapshot_id"] = "snap_original"
    spec["nodes"].append(
        {"id": "answer", "type": "answer.llm", "params": {"provider_id": "private", "model": "private-model"}}
    )
    spec["lanes"]["online"].append("answer")
    spec["edges"] += [["q", "answer"], ["fuse", "answer"]]
    clean, warnings = templates.portable(spec)
    assert len(warnings) == 2
    assert clean["nodes"][0]["params"]["snapshot_id"] == ""
    assert clean["nodes"][-1]["params"]["provider_id"] == "ollama"
    assert "private" not in str(clean)
    assert templates.portable(clean)[0] == clean
