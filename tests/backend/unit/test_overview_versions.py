"""STEP 07: P01 다음 할 일·진행 단계(실제 데이터) · 변화 문장은 같은 조건일 때만 · P06 버전 차이·같은 조건 결과 · 되돌리기는 새 버전."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.application import pipelines as plsvc
from rag_studio.application.versions import impact
from rag_studio.settings import Settings


@pytest.fixture
def app(tmp_path: Path, migrated_url: str):
    return create_app(
        Settings(data_dir=tmp_path / "d", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


def drain(app) -> None:
    jobs.run_pending(app.state.db, app.state.files)


def ov(client: TestClient, pid: str) -> dict:
    return client.get(f"/api/v1/projects/{pid}/overview").json()["data"]


def run_eval(client: TestClient, app, pid: str, did: str, vid: str, k: int = 5) -> str:
    r = client.post(f"/api/v1/projects/{pid}/evaluations", json={"dataset_id": did, "version_id": vid, "k": k})
    assert r.status_code == 202, r.json()
    drain(app)
    return r.json()["data"]["evaluation_id"]


def test_overview_next_action_follows_real_progress(client: TestClient, app):
    pid = client.post("/api/v1/projects:sample").json()["data"]["id"]
    drain(app)
    assert ov(client, pid)["next_action"]["kind"] == "create_snapshot"
    client.post(f"/api/v1/projects/{pid}/snapshots", json={})
    drain(app)
    assert ov(client, pid)["next_action"]["kind"] == "configure_pipeline"
    base = plsvc.guided_template(embedder="hash")
    client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=base)
    client.post(f"/api/v1/projects/{pid}/indexes", json={})
    drain(app)
    v1 = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/pipelines/default/versions/{v1}:activate")
    o = ov(client, pid)
    assert o["next_action"]["kind"] == "create_dataset" and o["active_version"]["seq"] == 1
    st = {x["key"]: x for x in o["stages"]}
    assert (
        st["sources"]["status"] == "done"
        and st["pipeline"]["detail"] == "v1 활성"
        and st["dataset"]["status"] == "todo"
    )
    did = client.post(f"/api/v1/projects/{pid}/datasets", json={"name": "기준"}).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/datasets/{did}:import-sample")
    o = ov(client, pid)
    assert o["next_action"]["kind"] == "review_cases" and o["next_action"]["label"] == "미검수 20개 열기"
    for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]:
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"})
    o = ov(client, pid)
    assert o["next_action"]["label"] == "지금 20문항으로 평가" and f"ds={did}" in o["next_action"]["href"]
    assert o["change"]["comparable"] is False and "기준 평가를 실행하면" in o["change_summary"]

    e1 = run_eval(client, app, pid, did, v1)
    o = ov(client, pid)
    assert o["next_action"]["kind"] in ("view_failures", "open_playground")
    assert o["change"]["comparable"] is False and "비교할 수 있는 평가가 아직 없어요" in o["change_summary"]
    assert {x["key"]: x for x in o["stages"]}["evaluation"]["detail"] == "최근 20/20문항"
    assert any(j["kind"] == "evaluation.run" for j in o["recent_jobs"])
    assert {x["key"]: x for x in o["readiness"]}["quality"]["status"] == "done"

    # 같은 조건의 두 번째 평가 → 수치 문장(값은 실제 평가 요약과 같다)
    narrow = copy.deepcopy(base)
    for n in narrow["nodes"]:
        if n["id"] in ("bm25", "dense"):
            n["params"]["k"] = 1
        if n["id"] == "fuse":
            n["params"]["top"] = 1
    client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=narrow)
    v2 = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    e2 = run_eval(client, app, pid, did, v2)
    ch = ov(client, pid)["change"]
    r1 = client.get(f"/api/v1/projects/{pid}/evaluations/{e1}").json()["data"]["metrics"]["recall"]
    r2 = client.get(f"/api/v1/projects/{pid}/evaluations/{e2}").json()["data"]["metrics"]["recall"]
    assert ch["comparable"] is True and ch["evaluation_ids"] == [e1, e2]
    assert ch["before"] == r1["value"] and ch["after"] == r2["value"] and ch["eligible_after"] == 18
    assert "v1" in ch["sentence"] and "v2" in ch["sentence"] and "분모 18" in ch["sentence"]
    if ch["before"] == ch["after"]:
        assert f"{ch['before']:.2f}으로 같아요" in ch["sentence"]
    else:
        assert f"{ch['before']:.2f} → {ch['after']:.2f}" in ch["sentence"]

    # An evaluated but inactive version does not change the current version readiness.
    assert {x["key"]: x for x in ov(client, pid)["readiness"]}["quality"]["status"] == "done"
    # 조건이 다른(k가 다른) 평가가 마지막이면 비교 문장을 만들지 않는다
    run_eval(client, app, pid, did, v2, k=3)
    assert ov(client, pid)["change"]["comparable"] is False

    response = client.post(
        f"/api/v1/projects/{pid}/sources", files=[("files", ("new.txt", b"New source with fresh facts."))]
    )
    assert response.is_success, response.text
    drain(app)
    o = ov(client, pid)
    assert o["next_action"]["kind"] == "refresh_snapshot"
    checks = {x["key"]: x for x in o["readiness"]}
    assert all(checks[k]["status"] == "todo" for k in ("snapshot", "index", "question", "quality", "release"))


def test_version_diff_and_restore_keeps_history(client: TestClient, app):
    pid = client.post("/api/v1/projects:sample").json()["data"]["id"]
    drain(app)
    client.post(f"/api/v1/projects/{pid}/snapshots", json={})
    drain(app)
    base = plsvc.guided_template(embedder="hash")
    client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=base)
    client.post(f"/api/v1/projects/{pid}/indexes", json={})
    drain(app)
    v1 = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    changed = copy.deepcopy(base)
    next(n for n in changed["nodes"] if n["id"] == "fuse")["params"]["top"] = 3
    changed["nodes"].append({"id": "ans", "type": "answer.extractive", "params": {}})
    changed["edges"] += [["q", "ans"], ["fuse", "ans"]]
    changed["lanes"]["online"].append("ans")
    client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=changed)
    v2 = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/pipelines/default/versions/{v2}:activate")

    did = client.post(f"/api/v1/projects/{pid}/datasets", json={"name": "기준"}).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/datasets/{did}:import-sample")
    for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]:
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"})
    url = f"/api/v1/projects/{pid}/pipelines/default/versions/{v1}/diff/{v2}"
    d = client.get(url).json()["data"]
    kinds = {(c["kind"], c["node"]) for c in d["changes"]}
    assert ("param_changed", "fuse") in kinds and ("node_added", "ans") in kinds and ("edge_added", "q→ans") in kinds
    assert ("lane_changed", "online") in kinds and d["same_config"] is False
    top = next(c for c in d["changes"] if c["kind"] == "param_changed")
    assert (top["path"], top["a"], top["b"]) == ("params.top", 10, 3)
    assert d["results"] == []  # 같은 조건 평가 없음

    run_eval(client, app, pid, did, v1)
    run_eval(client, app, pid, did, v2, k=3)  # 조건이 다름 → 비교 안 함
    assert client.get(url).json()["data"]["results"] == []
    run_eval(client, app, pid, did, v2)
    res = client.get(url).json()["data"]["results"]
    assert len(res) == 1 and res[0]["condition"]["k"] == 5
    assert res[0]["a"]["metrics"]["recall"]["eligible"] == res[0]["b"]["metrics"]["recall"]["eligible"] == 18

    before = client.get(f"/api/v1/projects/{pid}/pipelines/default/versions").json()["data"]
    r = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions/{v1}:restore").json()["data"]
    after = client.get(f"/api/v1/projects/{pid}/pipelines/default/versions").json()["data"]
    assert len(after) == len(before) + 1  # 이력을 지우지 않고 새 버전
    assert r["version"]["seq"] == 3 and r["version"]["note"] == "v1 되돌리기" and r["previous_active_id"] == v2
    assert r["version"]["config_hash"] == next(v for v in before if v["id"] == v1)["config_hash"]
    assert next(v for v in after if v["id"] == r["version"]["id"])["active"] is True
    assert {v["id"] for v in before} <= {v["id"] for v in after}
    other = client.post("/api/v1/projects", json={"name": "B"}).json()["data"]["id"]
    assert client.get(f"/api/v1/projects/{other}/pipelines/default/versions/{v1}/diff/{v2}").status_code == 404


def test_change_impact_tracks_descendants_and_offline_changes():
    base = plsvc.guided_template(embedder="hash")
    narrow = copy.deepcopy(base)
    next(n for n in narrow["nodes"] if n["id"] == "bm25")["params"]["k"] = 3
    result = impact(base, narrow)
    assert result["scope"] == "retrieval"
    assert result["requires_index"] is False
    assert {"bm25", "fuse"} <= set(result["affected_nodes"])
    rebuilt = copy.deepcopy(base)
    next(n for n in rebuilt["nodes"] if n["type"] == "index.bm25")["params"]["k1"] = 2.0
    assert impact(base, rebuilt)["requires_index"] is True
    assert impact(base, base)["scope"] == "unchanged"


def test_unparsed_source_is_next_action_before_snapshot(client: TestClient, app):
    pid = client.post("/api/v1/projects", json={"name": "처리 확인"}).json()["data"]["id"]
    response = client.post(
        f"/api/v1/projects/{pid}/sources", files=[("files", ("source.txt", b"pending source"))]
    )
    assert response.is_success
    assert ov(client, pid)["next_action"]["kind"] == "review_sources"
    drain(app)
    assert ov(client, pid)["next_action"]["kind"] == "create_snapshot"
