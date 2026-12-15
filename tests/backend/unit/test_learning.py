"""STEP 11 추천·도움말·실제 비교 계약."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import evaluations, jobs, learning, pipelines
from rag_studio.runtime import llm
from rag_studio.runtime.nodes import REGISTRY, validate_spec
from rag_studio.settings import Settings
from rag_studio.storage.models_data import Job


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


def ready(client: TestClient, app) -> str:
    pid = client.post("/api/v1/projects:sample").json()["data"]["id"]
    drain(app)
    assert client.post(f"/api/v1/projects/{pid}/snapshots", json={}).is_success
    drain(app)
    return pid


def frozen_dataset(client: TestClient, base: str) -> str:
    did = client.post(f"{base}/datasets", json={"name": "기준"}).json()["data"]["id"]
    assert client.post(f"{base}/datasets/{did}:import-sample").is_success
    for case in client.get(f"{base}/datasets/{did}/cases").json()["data"]:
        assert client.patch(f"{base}/cases/{case['id']}", json={"review_status": "reviewed"}).is_success
    return client.post(f"{base}/datasets/{did}:freeze").json()["data"]["frozen"]["id"]


def test_glossary_covers_all_registered_nodes_parameters_metrics():
    entries = learning.glossary()
    aliases = [alias for entry in entries.values() for alias in entry["aliases"]]
    required = {
        *(f"node.{n}" for n in REGISTRY),
        *(f"param.{n}.{p}" for n, node in REGISTRY.items() for p in node.schema().get("properties", {})),
        *(f"metric.{m['id']}" for m in evaluations.METRIC_CATALOG),
    }
    assert len(aliases) == len(set(aliases))
    assert required <= set(aliases)
    for term in required:
        entry = learning.concept(term)
        assert all(entry[k] for k in ("term", "short", "analogy", "when_to_change"))
        assert set(entry["related"]) <= entries.keys()
    assert learning.concept("param.fuse.rrf.k")["key"] == "rrf_k"
    assert learning.concept("param.retrieve.bm25.k")["key"] == "top_k"


@pytest.mark.parametrize("language", ["ko", "en", "mixed", "unknown"])
@pytest.mark.parametrize("profile", ["unknown", "low", "normal"])
@pytest.mark.parametrize("table", [True, False])
def test_recommendation_is_deterministic_and_executable(language, profile, table):
    stats = {
        "snapshot_id": "snap_fixture",
        "documents": 3,
        "revisions": 3,
        "revised_documents": 0,
        "chunks": 20,
        "sampled_chunks": 20,
        "language": language,
        "table_signal": table,
    }
    result = learning.candidates_for(stats, profile)
    assert result == learning.candidates_for(stats, profile)
    assert result["rule_version"] and len(result["candidates"]) == 3
    assert result["recommended"] == ("fast" if profile == "low" else "balanced")
    parsed = [pipelines.parse_spec(c["spec"]) for c in result["candidates"]]
    assert len({spec.config_hash() for spec in parsed}) == 3
    assert all(not validate_spec(spec) for spec in parsed)
    assert all(c["cost_est"] == 0 and c["tradeoffs"] for c in result["candidates"])
    balanced = result["candidates"][1]["spec"]
    tokenizer = next(n["params"]["tokenizer"] for n in balanced["nodes"] if n["id"] == "bm25_idx")
    assert tokenizer == ("kiwi" if language in ("ko", "mixed") else "char_bigram")
    width = next(n["params"]["k"] for n in balanced["nodes"] if n["id"] == "bm25")
    assert width == (15 if profile == "low" else 30 if table else 20)


def test_learning_api_isolation_and_empty(client: TestClient, app):
    pid = ready(client, app)
    other = client.post("/api/v1/projects", json={"name": "다른 프로젝트"}).json()["data"]["id"]
    base = f"/api/v1/projects/{pid}"
    assert client.get("/api/v1/glossary/metric.recall").json()["data"]["key"] == "recall"
    assert client.get("/api/v1/glossary/not-a-concept").status_code == 404
    assert client.get(f"{base}/insights", params={"term": "metric.recall"}).json()["data"]["metric"] is None
    rec = client.post(f"{base}/recommendations", json={}).json()["data"]
    assert rec == client.post(f"{base}/recommendations", json={}).json()["data"]
    assert rec["stats"]["chunks"] > 0 and rec["stats"]["documents"] > 0
    other_base = f"/api/v1/projects/{other}"
    assert client.post(f"{other_base}/recommendations", json={}).status_code == 422
    assert (
        client.post(f"{other_base}/recommendations", json={"snapshot_id": rec["stats"]["snapshot_id"]}).status_code
        == 404
    )
    assert client.get("/api/v1/projects/not-real/insights", params={"term": "metric.recall"}).status_code == 404


def test_three_real_candidates_and_report_metric_identity(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    did = frozen_dataset(client, base)
    draft = client.get(f"{base}/pipelines/default/draft").json()["data"]
    req = {"dataset_id": did, "split": "dev"}
    assert client.post(f"{base}/recommendations:experiment", json=req | {"split": "test"}).status_code == 422
    r = client.post(f"{base}/recommendations:experiment", json=req)
    assert r.status_code == 202, r.text
    out = r.json()["data"]
    assert len(out["version_ids"]) == 3
    # Windows의 시각 해상도/ID 정렬을 기다리지 않고 순서 역전을 강제로 재현한다.
    with app.state.db.session() as s:
        compare = s.get(Job, out["job_id"])
        assert compare is not None
        deps = compare.params["index_job_ids"]
        assert deps
        compare.created_at = datetime.now(UTC) - timedelta(days=1)
    assert jobs.run_one(app.state.db, app.state.files) in deps
    drain(app)
    job = client.get(f"/api/v1/jobs/{out['job_id']}").json()["data"]
    assert job["status"] == "succeeded", job["error"]
    exp = client.get(f"{base}/experiments/{out['experiment_id']}").json()["data"]
    assert len(exp["candidates"]) == 3
    assert all(c["status"] == "succeeded" and c["executed"] == c["total"] > 0 for c in exp["candidates"])
    assert exp["fixed"]["split"] == "dev"
    for candidate in exp["candidates"]:
        eid = candidate["evaluation_id"]
        report = client.get(f"{base}/evaluations/{eid}").json()["data"]
        for m in report["metrics"]:
            insight = client.get(f"{base}/insights", params={"term": f"metric.{m}", "evaluation_id": eid})
            assert insight.is_success, insight.text
            assert insight.json()["data"]["metric"] == report["metrics"][m]
            assert insight.json()["data"]["evaluation_id"] == eid
    other = client.post("/api/v1/projects", json={"name": "다른 프로젝트"}).json()["data"]["id"]
    eid = exp["candidates"][0]["evaluation_id"]
    assert (
        client.get(
            f"/api/v1/projects/{other}/insights", params={"term": "metric.recall", "evaluation_id": eid}
        ).status_code
        == 404
    )
    assert client.get(f"{base}/pipelines/default/draft").json()["data"] == draft
    assert len(client.get(f"{base}/pipelines/default/versions").json()["data"]) == 3


def test_parameter_experiment_uses_saved_draft_and_preserves_it(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    did = frozen_dataset(client, base)
    rec = client.post(f"{base}/recommendations", json={}).json()["data"]
    raw = rec["candidates"][0]["spec"]
    draft = client.put(f"{base}/pipelines/default/draft", json=raw).json()["data"]
    variants = learning.parameter_variants(raw, "bm25", "k")
    values = [next(n["params"]["k"] for n in c["spec"]["nodes"] if n["id"] == "bm25") for c in variants]
    assert len(set(values)) == 3 and 10 in values
    req = {"dataset_id": did, "split": "dev", "node_id": "bm25", "parameter": "k", "etag": draft["etag"]}
    assert client.post(f"{base}/learning:experiment", json=req | {"etag": draft["etag"] + 1}).status_code == 409
    r = client.post(f"{base}/learning:experiment", json=req)
    assert r.is_success, r.text
    drain(app)
    out = r.json()["data"]
    assert client.get(f"/api/v1/jobs/{out['job_id']}").json()["data"]["status"] == "succeeded"
    exp = client.get(f"{base}/experiments/{out['experiment_id']}").json()["data"]
    assert len(exp["candidates"]) == 3 and all(c["status"] == "succeeded" for c in exp["candidates"])
    assert client.get(f"{base}/pipelines/default/draft").json()["data"] == draft


def test_failed_index_dependency_blocks_all_evaluations(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    did = frozen_dataset(client, base)
    r = client.post(f"{base}/recommendations:experiment", json={"dataset_id": did, "split": "dev"})
    assert r.is_success, r.text
    out = r.json()["data"]
    with app.state.db.session() as s:
        compare = s.get(Job, out["job_id"])
        assert compare is not None
        dependencies = compare.params["index_job_ids"]
        assert dependencies
        jobs.cancel(s, dependencies[0])
    drain(app)
    job = client.get(f"/api/v1/jobs/{out['job_id']}").json()["data"]
    assert job["status"] == "failed"
    assert job["error"]["code"] == "INDEX_PREPARATION_FAILED"
    exp = client.get(f"{base}/experiments/{out['experiment_id']}").json()["data"]
    assert not exp["candidates"]


@pytest.mark.parametrize(
    ("purpose", "expected_task", "node_type"),
    [
        ("프린터 매뉴얼 오류 코드 검색", "technical", "expand.parent"),
        ("규정 개정 시행일 비교", "temporal", "query.decompose"),
        ("대화 맥락 검색", "conversation", "query.context"),
        ("복합 질문 다중 근거", "complex", "query.decompose"),
        ("의미 검색", "semantic", "query.expand"),
    ],
)
def test_purpose_recommendation_changes_actual_graph(client: TestClient, app, purpose, expected_task, node_type):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    body = {"purpose": purpose, "priority": "quality"}
    r = client.post(f"{base}/recommendations", json=body)
    assert r.is_success, r.text
    rec = r.json()["data"]
    assert rec["design"]["task"] == expected_task
    assert rec["recommended"] == "quality"
    assert rec["design"]["case_types"] and rec["design"]["prerequisites"]
    specs = [pipelines.parse_spec(candidate["spec"]) for candidate in rec["candidates"]]
    assert all(not validate_spec(spec) for spec in specs)
    assert node_type in {node.type for node in specs[2].nodes}
    assert node_type not in {node.type for node in specs[0].nodes}
    assert rec == client.post(f"{base}/recommendations", json=body).json()["data"]


def test_purpose_recommendation_respects_explicit_choice_and_latency(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    body = {"purpose": "프린터 매뉴얼", "task": "temporal", "priority": "latency"}
    rec = client.post(f"{base}/recommendations", json=body).json()["data"]
    assert rec["design"]["task"] == "temporal"
    assert rec["design"]["classification"] == "explicit"
    assert rec["recommended"] == "fast"


def test_purpose_graph_runs_real_dev_comparison(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    did = frozen_dataset(client, base)
    req = {"dataset_id": did, "purpose": "프린터 매뉴얼 후속 질문", "task": "technical"}
    expected = client.post(f"{base}/recommendations", json={"purpose": req["purpose"], "task": req["task"]})
    assert expected.is_success
    r = client.post(f"{base}/recommendations:experiment", json=req)
    assert r.status_code == 202, r.text
    out = r.json()["data"]
    drain(app)
    job = client.get(f"/api/v1/jobs/{out['job_id']}").json()["data"]
    assert job["status"] == "succeeded", job["error"]
    exp = client.get(f"{base}/experiments/{out['experiment_id']}").json()["data"]
    assert len(exp["candidates"]) == 3
    assert all(c["status"] == "succeeded" and c["executed"] == c["total"] > 0 for c in exp["candidates"])
    versions = client.get(f"{base}/pipelines/default/versions").json()["data"]
    assert {v["config_hash"] for v in versions if v["id"] in out["version_ids"]} == {
        pipelines.parse_spec(c["spec"]).config_hash() for c in expected.json()["data"]["candidates"]
    }


def test_assessment_plan_without_corpus_and_separate_upload(client: TestClient, app):
    pid = client.post("/api/v1/projects", json={"name": "자유 공모전"}).json()["data"]["id"]
    base = f"/api/v1/projects/{pid}"
    uploaded = client.post(
        f"{base}/assessment:extract",
        files={"file": ("rules.txt", "문제 해결 40%, 기술 구현 60%".encode(), "text/plain")},
    )
    assert uploaded.is_success, uploaded.text
    assert "문제 해결 40%" in uploaded.json()["data"]["text"]
    assert client.get(f"{base}/sources").json()["data"] == []
    plan = client.post(
        f"{base}/assessment:plan", json={"mode": "product", "question_source": "none", "primary_metric": "recall"}
    ).json()["data"]
    assert plan["official_score"] is None and plan["product_checks"]
    assert plan["official_criteria_status"] == "not_entered"
    assert plan["internal_search"]["primary_metric"] == "recall"
    assert any("자체 검증용" in step for step in plan["steps"])
    assert client.post(f"{base}/assessment:plan", json={"k": 0}).status_code == 422


def test_assessment_search_conditions_reach_actual_experiment(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    did = frozen_dataset(client, base)
    assessment = {
        "mode": "benchmark",
        "question_source": "provided",
        "official_criteria": "주최 측 기준은 별도 검수",
        "primary_metric": "recall",
        "k": 3,
    }
    r = client.post(f"{base}/recommendations", json={"assessment": assessment})
    assert r.is_success, r.text
    assert r.json()["data"]["assessment"]["official_score"] is None
    r = client.post(f"{base}/recommendations:experiment", json={"dataset_id": did, "assessment": assessment})
    assert r.is_success, r.text
    out = r.json()["data"]
    drain(app)
    exp = client.get(f"{base}/experiments/{out['experiment_id']}").json()["data"]
    assert exp["fixed"]["k"] == 3 and exp["primary_metric"] == "recall"
    assert len(exp["candidates"]) == 3
    assert all(c["status"] == "succeeded" for c in exp["candidates"])


def test_saved_brief_and_recommendation_k_contract(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    req = {"purpose": "개정 시행일 비교", "assessment": {"mode": "mixed", "k": 50, "primary_metric": "recall"}}
    saved = client.put(f"{base}/rag-brief", json=req)
    assert saved.is_success, saved.text
    assert client.get(f"{base}/rag-brief").json()["data"] == saved.json()["data"]
    r = client.post(f"{base}/recommendations", json=req)
    assert r.is_success, r.text
    rec = r.json()["data"]
    for candidate in rec["candidates"]:
        for node in candidate["spec"]["nodes"]:
            if node["type"] in ("retrieve.bm25", "retrieve.sparse"):
                assert node["params"]["k"] >= 50
            if node["type"] in ("fuse.rrf", "rerank.lexical"):
                assert node["params"]["top"] >= 50


def test_source_ideas_grounded_and_project_isolated(client: TestClient, app):
    pid = client.post("/api/v1/projects", json={"name": "Source ideas"}).json()["data"]["id"]
    base = f"/api/v1/projects/{pid}"
    other = client.post("/api/v1/projects", json={"name": "Empty project"}).json()["data"]["id"]
    assert client.get(f"{base}/source-ideas").json()["data"]["ideas"] == []
    raw = "프린터 매뉴얼. 오류 코드 E42가 발생하면 전원을 확인하세요.".encode()
    assert client.post(f"{base}/sources", files=[("files", ("manual.txt", raw))]).is_success
    drain(app)
    report = client.get(f"{base}/source-ideas").json()["data"]
    assert report["external_calls"] == 0 and report["sampled_documents"] == 1
    assert report["ideas"][0]["task"] == "technical"
    for idea in report["ideas"]:
        for evidence in idea["evidence"]:
            assert raw.decode()[evidence["char_start"] : evidence["char_end"]] == evidence["excerpt"]
    assert client.get(f"/api/v1/projects/{other}/source-ideas").json()["data"]["ideas"] == []
    assert client.get(f"{base}/source-ideas").json()["data"] == report


def test_first_build_requires_ready_index_and_preserves_existing_versions(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    snap = client.get(f"{base}/snapshots").json()["data"][0]["id"]
    request = {"snapshot_id": snap, "candidate_id": "balanced"}
    assert client.post(f"{base}/first-build", json=request | {"phase": "finish"}).status_code == 409
    result = client.post(f"{base}/first-build", json=request).json()["data"]
    assert result["status"] == "building"
    assert client.post(f"{base}/first-build", json=request).json()["data"]["job_id"] == result["job_id"]
    assert client.get(f"{base}/pipelines/default/draft").json()["data"]["active_version_id"] is None
    drain(app)
    result = client.post(f"{base}/first-build", json=request | {"phase": "finish"}).json()["data"]
    assert result["status"] == "active"
    draft = client.get(f"{base}/pipelines/default/draft").json()["data"]
    assert draft["active_version_id"] == result["version_id"]
    assert any(node["type"] == "answer.extractive" for node in draft["spec"]["nodes"])
    assert client.post(f"{base}/first-build", json=request).status_code == 409
    query = client.post(f"{base}/query", json={"question": "연차는 며칠인가요?", "mode": "answer"})
    assert query.is_success, query.text


def test_first_build_local_model_is_opt_in_and_blocks_external_provider(
    client: TestClient, app, monkeypatch: pytest.MonkeyPatch
):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    snap = client.get(f"{base}/snapshots").json()["data"][0]["id"]
    request = {"snapshot_id": snap, "candidate_id": "balanced", "ollama_model": "qwen2.5:1.5b"}
    assert client.post(f"{base}/first-build", json=request | {"ollama_model": " "}).status_code == 422
    settings = "/api/v1/settings/providers"
    assert client.patch(
        settings,
        json={"items": [{"id": "ollama", "kind": "openai_compat", "base_url": "https://api.example.com"}]},
    ).is_success
    blocked = client.post(f"{base}/first-build", json=request)
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "LOCAL_PROVIDER_REQUIRED"
    assert client.patch(
        settings,
        json={"items": [{"id": "ollama", "kind": "ollama", "base_url": "http://127.0.0.1:11434"}]},
    ).is_success
    monkeypatch.setattr(llm, "installed_ollama_models", lambda _url: [])
    missing = client.post(f"{base}/first-build", json=request)
    assert missing.status_code == 422 and missing.json()["error"]["code"] == "OLLAMA_MODEL_NOT_INSTALLED"
    monkeypatch.setattr(llm, "installed_ollama_models", lambda _url: ["qwen2.5:1.5b"])
    assert client.post(f"{base}/first-build", json=request).is_success
    drain(app)
    monkeypatch.setattr(llm, "installed_ollama_models", lambda _url: [])
    assert client.post(f"{base}/first-build", json=request | {"phase": "finish"}).status_code == 422
    assert client.get(f"{base}/pipelines/default/draft").json()["data"]["active_version_id"] is None
    monkeypatch.setattr(llm, "installed_ollama_models", lambda _url: ["qwen2.5:1.5b"])
    assert client.post(f"{base}/first-build", json=request | {"phase": "finish"}).is_success
    draft = client.get(f"{base}/pipelines/default/draft").json()["data"]
    answer = next(n for n in draft["spec"]["nodes"] if n["type"] == "answer.llm")
    assert answer["params"]["model"] == "qwen2.5:1.5b"
    assert answer["params"]["prompt_profile"] == "grounded"
    assert answer["params"]["recover_missing_citation"] is False


def test_source_ideas_snapshot_bound_and_tail_evidence(client: TestClient, app):
    pid = client.post("/api/v1/projects", json={"name": "Snapshot ideas"}).json()["data"]["id"]
    base = f"/api/v1/projects/{pid}"
    raw = ("neutral material " * 850 + "manual error code E42").encode()
    assert client.post(f"{base}/sources", files=[("files", ("original.txt", raw))]).is_success
    drain(app)
    assert client.post(f"{base}/snapshots", json={}).is_success
    drain(app)
    snap = client.get(f"{base}/snapshots").json()["data"][0]
    assert client.post(f"{base}/sources", files=[("files", ("new.txt", b"policy effective date"))]).is_success
    drain(app)
    report = client.get(f"{base}/source-ideas", params={"snapshot_id": snap["id"]}).json()["data"]
    assert report["snapshot_id"] == snap["id"] and report["ready_documents"] == 1
    assert report["sampled_chars"] < report["total_chars"]
    technical = next(i for i in report["ideas"] if i["task"] == "technical")
    for e in technical["evidence"]:
        assert e["revision_id"] in snap["revision_ids"]
        assert raw.decode()[e["char_start"] : e["char_end"]] == e["excerpt"]
        assert e["char_start"] > 8000
    assert all(i["task"] != "temporal" for i in report["ideas"])
    other = client.post("/api/v1/projects", json={"name": "other"}).json()["data"]["id"]
    assert client.get(f"/api/v1/projects/{other}/source-ideas", params={"snapshot_id": snap["id"]}).status_code == 404


def test_first_build_recovery_requires_explicit_local_selection(
    client: TestClient, app, monkeypatch: pytest.MonkeyPatch
):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    snap = client.get(f"{base}/snapshots").json()["data"][0]["id"]
    request = {"snapshot_id": snap, "candidate_id": "balanced", "recover_missing_citation": True}
    denied = client.post(f"{base}/first-build", json=request)
    assert denied.status_code == 422 and denied.json()["error"]["code"] == "LOCAL_PROVIDER_REQUIRED"
    monkeypatch.setattr(llm, "installed_ollama_models", lambda _url: ["qwen2.5:1.5b"])
    request["ollama_model"] = "qwen2.5:1.5b"
    assert client.post(f"{base}/first-build", json=request).is_success
    drain(app)
    assert client.post(f"{base}/first-build", json=request | {"phase": "finish"}).is_success
    draft = client.get(f"{base}/pipelines/default/draft").json()["data"]
    answer = next(n for n in draft["spec"]["nodes"] if n["type"] == "answer.llm")
    assert answer["params"]["recover_missing_citation"] is True


@pytest.mark.parametrize(
    ("task", "signals", "expected"),
    [
        ("complex", {"reference_signal_chunks": 2}, "retrieve.graph"),
        ("semantic", {"dense_ready": True}, "retrieve.dense"),
    ],
)
def test_design_uses_available_data_and_model_without_changing_baselines(task, signals, expected):
    from rag_studio.runtime import design_advisor

    stats = {
        "snapshot_id": "snap_fixture",
        "documents": 3,
        "revisions": 3,
        "revised_documents": 0,
        "chunks": 20,
        "sampled_chunks": 20,
        "language": "en",
        "table_signal": False,
        **signals,
    }
    baseline = learning.candidates_for(stats, "normal")
    result = design_advisor.adapt(learning.candidates_for(stats, "normal"), "", task, "balanced")
    assert result["recommended"] == "balanced"
    assert result["candidates"][:2] == baseline["candidates"][:2]
    spec = pipelines.parse_spec(result["candidates"][2]["spec"])
    assert not validate_spec(spec)
    assert expected in {node.type for node in spec.nodes}


def test_graph_candidate_can_be_generated_by_diagnostic_improvement():
    from rag_studio.runtime import improvement_graph

    stats = {
        "snapshot_id": "snap_fixture",
        "documents": 3,
        "revisions": 3,
        "revised_documents": 0,
        "chunks": 20,
        "sampled_chunks": 20,
        "language": "en",
        "table_signal": False,
    }
    base = learning.candidates_for(stats, "normal")["candidates"][0]["spec"]
    variants = improvement_graph.variants(base, 5)
    graph = next(row for row in variants if row["label"] == "원문 관계 그래프 검색")
    assert not validate_spec(pipelines.parse_spec(graph["spec"]))
    assert "retrieve.bm25" in {n["type"] for n in base["nodes"]}


def test_coverage_plan_never_counts_test_or_train_and_fills_only_missing():
    from rag_studio.runtime import question_profiles

    cases = [
        {"qtype": "fact", "split": "dev", "review_status": "reviewed"},
        {"qtype": "fact", "split": None, "review_status": "draft"},
        {"qtype": "fact", "split": "dev", "source_split": "test", "review_status": "reviewed"},
        {"qtype": "fact", "split": "train", "review_status": "reviewed"},
        {"qtype": "fact", "split": "test", "review_status": "reviewed"},
        {"qtype": "fact", "split": "dev", "review_status": "excluded"},
    ]
    report = question_profiles.coverage_plan("general", 30, cases)
    fact = next(row for row in report["rows"] if row["type"] == "fact")
    assert fact == {"type": "fact", "target": 9, "reviewed_dev": 1, "pending_draft": 1, "missing": 7}
    assert sum(report["next_batch"].values()) == 20
    missing = {row["type"]: row["missing"] for row in report["rows"]}
    assert all(n <= missing[k] for k, n in report["next_batch"].items())


def test_coverage_api_is_project_scoped(client: TestClient, app):
    pid = ready(client, app)
    base = f"/api/v1/projects/{pid}"
    did = frozen_dataset(client, base)
    response = client.get(f"{base}/datasets/{did}/coverage-plan")
    assert response.is_success
    assert response.json()["data"]["can_generate"] is False
    other = client.post("/api/v1/projects", json={"name": "coverage other"}).json()["data"]["id"]
    assert client.get(f"/api/v1/projects/{other}/datasets/{did}/coverage-plan").status_code == 404


def test_independent_cycle_review_rejects_reused_questions_and_test():
    from rag_studio.application import improvement_cycle
    from rag_studio.errors import DomainError
    from rag_studio.storage.models_data import EvaluationRow

    def evaluation(target, dataset, question, split="dev"):
        return EvaluationRow(
            id=target + dataset,
            target=target,
            dataset_id=dataset,
            split=split,
            mode="retrieve",
            snapshot_id="snap",
            k=5,
            metric_def_version="v1",
            metrics=["recall"],
            limits={},
            case_ids=["case"],
            preflight={"case_input_sha256": "digest", "question_hashes": [question]},
        )

    state = {"source_version": "base", "recommended_version_id": "best"}
    origin = evaluation("base", "tuning", "old")
    left = evaluation("base", "review", "new")
    right = evaluation("best", "review", "new")
    improvement_cycle._review_conditions(state, origin, left, right)
    left.preflight = {**left.preflight, "question_hashes": ["old"]}
    right.preflight = {**right.preflight, "question_hashes": ["old"]}
    with pytest.raises(DomainError):
        improvement_cycle._review_conditions(state, origin, left, right)
    left = evaluation("base", "review", "new", "test")
    right = evaluation("best", "review", "new", "test")
    with pytest.raises(DomainError):
        improvement_cycle._review_conditions(state, origin, left, right)
