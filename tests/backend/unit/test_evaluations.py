"""STEP 06b 평가 실행: 실행 전 점검 분모 = 결과 분모(P12 완료 기준) · 실패 0점(시간 초과) vs 제외 · 실패 분류 · 유형별 합계 = 전체 ·
원인 확정 · 재시도 이어서 실행 · 리포트 · 격리."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import evaluations as evsvc
from rag_studio.application import jobs
from rag_studio.application import pipelines as plsvc
from rag_studio.application import query as qsvc
from rag_studio.runtime import llm
from rag_studio.runtime.execution_cache import ExecutionCache
from rag_studio.settings import Settings


@pytest.fixture
def app(tmp_path: Path, migrated_url: str):
    instance = create_app(
        Settings(data_dir=tmp_path / "d", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    try:
        yield instance
    finally:
        instance.state.db.engine.dispose()


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


def drain(app) -> None:
    jobs.run_pending(app.state.db, app.state.files)


def setup(
    client: TestClient, app, answer: bool = True, activate: bool = True, split_cases: bool = True
) -> tuple[str, str]:
    """샘플 프로젝트 + 해시 임베딩 템플릿(+추출형 답변) 색인·버전 적용 + 샘플 평가셋(전부 검수 완료)."""
    pid = client.post("/api/v1/projects:sample").json()["data"]["id"]
    drain(app)
    client.post(f"/api/v1/projects/{pid}/snapshots", json={})
    drain(app)
    spec = plsvc.guided_template(embedder="hash")
    if answer:
        spec["nodes"].append({"id": "ans", "type": "answer.extractive", "params": {}})
        spec["edges"] += [["q", "ans"], ["fuse", "ans"]]
        spec["lanes"]["online"].append("ans")
    client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=spec)
    client.post(f"/api/v1/projects/{pid}/indexes", json={})
    drain(app)
    if activate:
        vid = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
        client.post(f"/api/v1/projects/{pid}/pipelines/default/versions/{vid}:activate")
    did = client.post(f"/api/v1/projects/{pid}/datasets", json={"name": "기준"}).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/datasets/{did}:import-sample")
    for c in client.get(f"/api/v1/projects/{pid}/datasets/{did}/cases").json()["data"]:
        client.patch(f"/api/v1/projects/{pid}/cases/{c['id']}", json={"review_status": "reviewed"})
    if split_cases:
        client.post(f"/api/v1/projects/{pid}/datasets/{did}:split")
    return pid, did


def pf(client: TestClient, pid: str, **body):
    r = client.post(f"/api/v1/projects/{pid}/evaluations:preflight", json=body).json()
    assert "data" in r, r
    return r["data"]


def codes(p: dict) -> set[str]:
    return {b["code"] for b in p["blockers"]}


def run_eval(client: TestClient, app, pid: str, **body) -> dict:
    r = client.post(f"/api/v1/projects/{pid}/evaluations", json=body)
    assert r.status_code == 202, r.json()
    drain(app)
    eid = r.json()["data"]["evaluation_id"]
    return client.get(f"/api/v1/projects/{pid}/evaluations/{eid}").json()["data"]


def test_preflight_blockers(client: TestClient, app):
    bare = client.post("/api/v1/projects", json={"name": "빈"}).json()["data"]["id"]
    client.put(f"/api/v1/projects/{bare}/pipelines/default/draft", json=plsvc.guided_template(embedder="hash"))
    bv = client.post(f"/api/v1/projects/{bare}/pipelines/default/versions", json={}).json()["data"]["id"]
    bd = client.post(f"/api/v1/projects/{bare}/datasets", json={"name": "x"}).json()["data"]["id"]
    assert {"SNAPSHOT_REQUIRED", "NO_CASES"} <= codes(pf(client, bare, dataset_id=bd, version_id=bv))
    pid, did = setup(client, app, activate=False)
    p = pf(client, pid, dataset_id=did)
    assert "VERSION_REQUIRED" in codes(p)
    vid = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    assert pf(client, pid, dataset_id=did, version_id=vid)["blockers"] == []
    assert "FINAL_CONFIRM_REQUIRED" in codes(pf(client, pid, dataset_id=did, version_id=vid, split="test"))
    assert "FINAL_DATASET_UNFROZEN" in codes(
        pf(client, pid, dataset_id=did, version_id=vid, split="test", confirm_final=True)
    )
    frozen = client.post(f"/api/v1/projects/{pid}/datasets/{did}:freeze").json()["data"]["frozen"]["id"]
    assert pf(client, pid, dataset_id=frozen, version_id=vid, split="test", confirm_final=True)["blockers"] == []
    p2 = pf(
        client, pid, dataset_id=did, version_id=vid, metrics=["recall", "abstention_accuracy", "faithfulness_judge"]
    )
    assert {"METRIC_NEEDS_ANSWER", "JUDGE_REQUIRED"} <= codes(p2)
    r = client.post(f"/api/v1/projects/{pid}/evaluations", json={"dataset_id": did})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EVAL_BLOCKED"  # 차단되면 Job 없음
    empty = client.post(f"/api/v1/projects/{pid}/datasets", json={"name": "빈 셋"}).json()["data"]["id"]
    assert "NO_CASES" in codes(pf(client, pid, dataset_id=empty, version_id=vid))
    # 색인 오래됨: 새 스냅샷이 생기면 이 버전의 색인이 없어 실행 차단
    client.post(f"/api/v1/projects/{pid}/snapshots", json={"chunk_config": {"max_chars": 150}})
    drain(app)
    assert "INDEX_REQUIRED" in codes(pf(client, pid, dataset_id=did, version_id=vid))


def test_full_run_denominators_match_preflight(client: TestClient, app):
    pid, did = setup(client, app, split_cases=False)
    p = pf(client, pid, dataset_id=did, mode="answer", k=5)
    assert p["blockers"] == [] and p["est_time_is_estimate"] is True and p["est_cost"] == 0.0
    cnt = p["eligible_counts"]
    assert cnt["total"] == 20 and cnt["unanswerable"] == 2 and cnt["retrieval_eligible"] == 18
    sm = run_eval(client, app, pid, dataset_id=did, mode="answer", k=5)
    assert sm["executed"] == sm["total"] == 20 and sm["partial"] is False
    rec = sm["metrics"]["recall"]
    assert rec["n"] == cnt["total"] and rec["eligible"] == cnt["retrieval_eligible"]  # 점검 분모 = 결과 분모
    assert rec["excluded"] == cnt["retrieval_excluded"] and rec["failed"] == 0 and rec["k"] == 5
    assert 0.0 <= rec["value"] <= 1.0
    ab = sm["metrics"]["abstention_accuracy"]
    assert ab["n"] == 20 and ab["eligible"] == 20
    assert sum(t["n"] for t in sm["by_type"]) == 20  # 유형별 합계 = 전체
    assert sum(t["metrics"]["recall"]["eligible"] for t in sm["by_type"]) == rec["eligible"]
    assert sm["interpretation"]["sentences"] and "Recall" in sm["interpretation"]["sentences"][0]
    job = client.get(f"/api/v1/jobs/{sm['job_id']}").json()["data"]
    assert job["status"] == "succeeded"
    runs = client.get(f"/api/v1/projects/{pid}/runs").json()["data"]
    assert sum(1 for r in runs if r["group_id"] == sm["id"]) == 20  # 문항마다 Run·Trace가 남는다
    cases = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases").json()["data"]
    failed = [c for c in cases if c["cause"]]
    assert sum(v["count"] for v in sm["failures"].values()) == len(failed)
    for c in failed:
        assert c["cause"] != "system_error" and c["diagnosis"]["hypotheses"]


def test_timeout_is_zero_not_excluded_and_not_abstain(client: TestClient, app, monkeypatch: pytest.MonkeyPatch):
    pid, did = setup(client, app, split_cases=False)
    # 1초씩 증가하는 단조 시계로 0.5초 마감을 확실히 넘긴다.
    ticks = count(100)
    monkeypatch.setattr(llm, "monotonic", lambda: float(next(ticks)))
    sm = run_eval(client, app, pid, dataset_id=did, mode="answer", limits={"timeout_s": 0.5})
    rec = sm["metrics"]["recall"]
    assert rec["failed"] == 18 and rec["value"] == 0.0 and rec["excluded"] == 2  # 실패 0점, 답변 불가는 제외
    assert sm["metrics"]["abstention_accuracy"]["failed"] == 20  # 시간 초과는 보류로 세지 않음
    assert set(sm["failures"]) == {"system_error"} and sm["failures"]["system_error"]["count"] == 20
    job = client.get(f"/api/v1/jobs/{sm['job_id']}").json()["data"]
    assert job["status"] == "failed" and job["error"]["code"] == "ITEMS_FAILED"
    # 재시도: 이미 끝난 문항은 건너뛴다(중복 결과 없음)
    client.post(f"/api/v1/jobs/{sm['job_id']}:retry")
    drain(app)
    again = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}").json()["data"]
    assert again["executed"] == 20


def test_diagnosis_confirm_and_reports(client: TestClient, app):
    pid, did = setup(client, app, answer=False)
    sm = run_eval(client, app, pid, dataset_id=did, k=1)
    assert "abstention_accuracy" not in sm["metrics"]
    cases = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases").json()["data"]
    one = cases[0]
    base = f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases/{one['id']}"
    d = client.get(base).json()["data"]
    assert d["question"] and d["trace"] and "gold_locators" in d
    assert client.post(f"{base}/diagnosis", json={"confirmed_cause": "엉뚱함"}).status_code == 422
    r = client.post(f"{base}/diagnosis", json={"confirmed_cause": "rank_low", "note": "k가 작음"}).json()["data"]
    assert r["confirmed_cause"] == "rank_low" and r["note"] == "k가 작음"
    sm2 = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}").json()["data"]
    assert sm2["failures"]["rank_low"]["confirmed"] >= 1
    filt = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases", params={"cause": "rank_low"}).json()
    assert one["id"] in [c["id"] for c in filt["data"]]
    md = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/report.md")
    assert md.status_code == 200 and "평가 리포트" in md.text and "| recall |" in md.text
    csv_text = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases.csv").text
    assert len(csv_text.strip().splitlines()) == sm["total"] + 1
    sm3 = run_eval(client, app, pid, dataset_id=did, k=1)
    assert sm["id"] in sm3["comparable_with"]  # 같은 평가셋·split·k·지표 정의 → 비교 가능
    other = client.post("/api/v1/projects", json={"name": "B"}).json()["data"]["id"]
    assert client.get(f"/api/v1/projects/{other}/evaluations/{sm['id']}").status_code == 404
    assert client.get(f"/api/v1/projects/{other}/evaluations/{sm['id']}/cases/{one['id']}").status_code == 404


def test_interpretation_without_data_does_not_break():
    out = evsvc.interpret({}, [], {}, 0, 0)
    assert out["sentences"] == ["평가 가능한 문항(답변 가능 + 정답 근거 있음)이 없어 검색 지표를 계산하지 못했어요."]
    assert evsvc.interpret({"recall": {"value": None}}, [], {}, 3, 5)["sentences"][0] == "5문항 중 3문항만 실행됐어요."


def test_paid_llm_preflight_blocks_without_calls(client: TestClient, app, monkeypatch: pytest.MonkeyPatch):
    pid, did = setup(client, app, answer=False, activate=False, split_cases=False)
    spec = plsvc.guided_template(embedder="hash")
    spec["nodes"].append(
        {"id": "ans", "type": "answer.llm", "params": {"provider_id": "ext", "model": "gpt-x", "max_tokens": 100}}
    )
    spec["edges"] += [["q", "ans"], ["fuse", "ans"]]
    spec["lanes"]["online"].append("ans")
    client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=spec)
    vid = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    monkeypatch.setenv("RS_EXT_KEY", "sk-test-not-real")  # check-secrets: allow
    ext = {"id": "ext", "kind": "openai_compat", "base_url": "https://api.example.com", "api_key_env": "RS_EXT_KEY"}
    client.patch("/api/v1/settings/providers", json={"items": [ext]})
    body = {"dataset_id": did, "version_id": vid, "mode": "answer"}
    assert "EXTERNAL_BLOCKED" in codes(pf(client, pid, **body))
    client.patch("/api/v1/settings/security", json={"external_transfer": "ask"})
    assert "BUDGET_ZERO" in codes(pf(client, pid, **body))  # 유료 지표 + 0원 한도 차단
    client.patch("/api/v1/settings/budget", json={"app_limit": 5000})
    client.patch(f"/api/v1/projects/{pid}", json={"budget_limit": 3000})
    assert "PRICE_UNKNOWN" in codes(pf(client, pid, **body))
    price = {"provider_kind": "openai_compat", "model": "gpt-x", "input_per_1k": 1.0, "output_per_1k": 4.0}
    client.patch("/api/v1/settings/pricing", json={"items": [price | {"updated_at": "2026-12-01"}]})
    p = pf(client, pid, **body)
    assert codes(p) == {"COST_CONFIRM_REQUIRED"} and p["est_cost"] == pytest.approx(20 * 2.4)  # 20문항 × 1회 추정
    assert "COST_LIMIT" in codes(pf(client, pid, **body, confirm_cost=True, limits={"max_cost": 10}))
    assert pf(client, pid, **body, confirm_cost=True)["blockers"] == []
    assert "COST_CONFIRM_REQUIRED" in codes(pf(client, pid, **body, confirm_cost="false"))
    judge_body = body | {
        "metrics": ["recall", "faithfulness_judge"],
        "judge": {"provider_id": "ext", "model": "gpt-x", "max_tokens": 100},
        "confirm_cost": True,
    }
    # 각 호출의 예상 총액은 48원, 합계 96원이다.
    combined = pf(client, pid, **judge_body, limits={"max_cost": 70})
    assert combined["est_cost"] == pytest.approx(96.0)
    assert "COST_LIMIT" in codes(combined)
    client.patch(f"/api/v1/projects/{pid}", json={"budget_limit": 70})
    assert "BUDGET_EXCEEDED" in codes(pf(client, pid, **judge_body))


def test_interpretation_names_weakest_type_only_when_types_differ():
    def mr(v: float) -> dict:
        return {"recall": {"value": v, "k": 5, "eligible": 1, "failed": 0}}

    same = [{"type": "a", "metrics": mr(1.0)}, {"type": "b", "metrics": mr(1.0)}]
    rec = {"recall": {"value": 1.0, "k": 5, "eligible": 2, "failed": 0}}
    assert not any("가장 약한" in x for x in evsvc.interpret(rec, same, {}, 2, 2)["sentences"])
    diff = [{"type": "a", "metrics": mr(1.0)}, {"type": "b", "metrics": mr(0.5)}]
    assert any("'b'" in x for x in evsvc.interpret(rec, diff, {}, 2, 2)["sentences"])


@pytest.mark.parametrize("cap", [False, True])
def test_paid_generation_and_judge_settle_in_same_case(
    client: TestClient, app, monkeypatch: pytest.MonkeyPatch, cap: bool
):
    """생성·판정 각각 독립 정산. 한도 초과 정산 뒤 다음 호출 차단 및 부분 결과 보존."""
    pid, did = setup(client, app, answer=False, activate=False)
    spec = plsvc.guided_template(embedder="hash")
    spec["nodes"].append(
        {"id": "ans", "type": "answer.llm", "params": {"provider_id": "ext", "model": "gpt-x", "max_tokens": 100}}
    )
    spec["edges"] += [["q", "ans"], ["fuse", "ans"]]
    spec["lanes"]["online"].append("ans")
    assert client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=spec).is_success
    vid = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    monkeypatch.setenv("RS_EXT_KEY", "test-only")  # check-secrets: allow
    ext = {"id": "ext", "kind": "openai_compat", "base_url": "https://api.example.com", "api_key_env": "RS_EXT_KEY"}
    assert client.patch("/api/v1/settings/providers", json={"items": [ext]}).is_success
    assert client.patch("/api/v1/settings/security", json={"external_transfer": "ask"}).is_success
    assert client.patch("/api/v1/settings/budget", json={"app_limit": 5000}).is_success
    assert client.patch(f"/api/v1/projects/{pid}", json={"budget_limit": 3000}).is_success
    price = {"provider_kind": "openai_compat", "model": "gpt-x", "input_per_1k": 1.0, "output_per_1k": 4.0}
    assert client.patch("/api/v1/settings/pricing", json={"items": [price | {"updated_at": "2026-12-01"}]}).is_success
    calls = []
    body = {
        "dataset_id": did,
        "version_id": vid,
        "split": "dev",
        "mode": "answer",
        "metrics": ["recall", "faithfulness_judge"],
        "judge": {"provider_id": "ext", "model": "gpt-x", "max_tokens": 100},
        "confirm_cost": True,
    }
    estimate = pf(client, pid, **body)["est_cost"]
    limit = estimate + 1

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        text = "근거에 따른 답변 [1]" if len(calls) % 2 else "판정: 1"
        # 실제 사용량은 사전 추정과 다를 수 있다. 첫 문항의 판정 정산에서 한도 초과를 재현.
        tin = int(limit * 1000) + 100 if cap and len(calls) == 2 else 100
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}}],
                "usage": {"prompt_tokens": tin, "completion_tokens": 10},
            },
        )

    monkeypatch.setattr(qsvc, "TRANSPORT", httpx.MockTransport(handler))
    sm = run_eval(client, app, pid, **body, limits={"max_cost": limit} if cap else {})
    assert sm["total"] > 1
    usage = client.get("/api/v1/usage").json()["data"]
    assert sm["cost"]["tracked"] is True
    assert sm["cost"]["tracked_calls"] == usage["calls"] == len(calls)
    assert sm["cost"]["settled_est"] == pytest.approx(usage["total_cost_est"])
    assert sm["cost"]["reserved_est"] == usage["reserved_cost_est"] == 0
    assert usage["unknown_reservations"] == 0
    if cap:
        assert len(calls) == 2 and sm["executed"] == 1 and sm["partial"] is True
        assert sm["metrics"]["faithfulness_judge"]["scored"] == 1
        assert sm["cost"]["settled_est"] > limit
        job = client.get(f"/api/v1/jobs/{sm['job_id']}").json()["data"]
        assert job["status"] == "partial" and job["error"]["code"] == "EVAL_COST_LIMIT"
        assert job["error"]["retryable"] is False
        assert client.post(f"/api/v1/jobs/{sm['job_id']}:retry").status_code == 409
        cases = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases").json()["data"]
        assert len(cases) == 1  # 미실행 문항은 실패 0점으로 채우지 않는다
    else:
        assert sm["executed"] == sm["total"]
        assert sm["metrics"]["faithfulness_judge"]["scored"] == sm["total"]
        assert len(calls) == 2 * sm["total"]
        assert usage["total_cost_est"] == pytest.approx(0.14 * len(calls))


def test_generation_and_judge_share_deadline(client: TestClient, app, monkeypatch: pytest.MonkeyPatch):
    """생성 뒤 남은 시간만 판정에 할당하고, 판정 timeout도 문항 실패로 기록한다."""
    pid, did = setup(client, app, answer=False, activate=False)
    spec = plsvc.guided_template(embedder="hash")
    spec["nodes"].append({"id": "ans", "type": "answer.llm", "params": {"provider_id": "ollama", "model": "qwen"}})
    spec["edges"] += [["q", "ans"], ["fuse", "ans"]]
    spec["lanes"]["online"].append("ans")
    assert client.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=spec).is_success
    vid = client.post(f"/api/v1/projects/{pid}/pipelines/default/versions", json={}).json()["data"]["id"]
    timeouts: list[float] = []
    # 실제 OS 시계의 해상도·스케줄링에 의존하지 않고 생성에 2초가 걸린 상황을 재현한다.
    clock = [100.0]
    monkeypatch.setattr(llm, "monotonic", lambda: clock[0])

    def handler(req: httpx.Request) -> httpx.Response:
        timeouts.append(req.extensions["timeout"]["read"])
        if len(timeouts) % 2 == 0:
            clock[0] += 8.0
            raise httpx.ReadTimeout("판정 시간 초과", request=req)
        clock[0] += 2.0
        return httpx.Response(
            200,
            json={"message": {"content": "근거에 따른 답변 [1]"}, "prompt_eval_count": 9, "eval_count": 3},
        )

    monkeypatch.setattr(qsvc, "TRANSPORT", httpx.MockTransport(handler))
    sm = run_eval(
        client,
        app,
        pid,
        dataset_id=did,
        version_id=vid,
        split="dev",
        mode="answer",
        metrics=["recall", "faithfulness_judge", "abstention_accuracy"],
        judge={"provider_id": "ollama", "model": "qwen"},
        limits={"timeout_s": 10},
    )
    assert sm["total"] > 0 and sm["executed"] == sm["total"]
    assert len(timeouts) == 2 * sm["total"]
    assert timeouts == [10.0, 8.0] * sm["total"]
    assert sm["metrics"]["faithfulness_judge"]["failed"] == sm["total"]
    assert sm["metrics"]["abstention_accuracy"]["failed"] == sm["total"]
    cases = client.get(f"/api/v1/projects/{pid}/evaluations/{sm['id']}/cases").json()["data"]
    assert all(c["failed"] and c["failure_reason"] == "TIMEOUT" for c in cases)
    assert all(c["latency_ms"] == pytest.approx(10000) for c in cases)


def test_expired_case_does_not_start_llm(client: TestClient, app, monkeypatch: pytest.MonkeyPatch):
    pid, did = setup(client, app)
    ticks = count(100)
    monkeypatch.setattr(llm, "monotonic", lambda: float(next(ticks)))
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        raise AssertionError("마감 뒤 호출 금지")

    monkeypatch.setattr(qsvc, "TRANSPORT", httpx.MockTransport(handler))
    sm = run_eval(
        client,
        app,
        pid,
        dataset_id=did,
        mode="answer",
        metrics=["recall", "faithfulness_judge"],
        judge={"provider_id": "ollama", "model": "qwen"},
        limits={"timeout_s": 0.5},
    )
    assert calls == []
    assert sm["executed"] == sm["total"]
    assert sm["metrics"]["faithfulness_judge"]["failed"] == sm["total"]


def test_final_test_lock_and_copy_protection(client: TestClient, app):
    pid, did = setup(client, app)
    base = f"/api/v1/projects/{pid}"
    frozen = client.post(f"{base}/datasets/{did}:freeze").json()["data"]
    fid, nxt = frozen["frozen"]["id"], frozen["next"]["id"]
    ntest = frozen["frozen"]["splits"]["test"]
    assert ntest > 0
    assert pf(client, pid, dataset_id=fid)["eligible_counts"]["total"] == 20 - ntest
    assert "FINAL_CONFIRM_REQUIRED" in codes(pf(client, pid, dataset_id=fid, split="test", confirm_final="true"))
    assert pf(client, pid, dataset_id=fid, split="test", confirm_final=True)["blockers"] == []
    sm = run_eval(client, app, pid, dataset_id=fid, split="test", confirm_final=True)
    assert sm["final"] is True and sm["executed"] == ntest
    assert client.get(f"{base}/datasets/{fid}").json()["data"]["final_test"]["evaluation_id"] == sm["id"]
    assert "FINAL_TEST_USED" in codes(pf(client, pid, dataset_id=fid, split="test", confirm_final=True))
    assert client.post(f"/api/v1/jobs/{sm['job_id']}:retry").status_code == 409
    assert (
        client.post(f"{base}/evaluations", json={"dataset_id": fid, "split": "test", "confirm_final": True}).status_code
        == 409
    )
    copied = client.post(f"{base}/datasets/{nxt}:freeze").json()["data"]["frozen"]["id"]
    original_questions = client.get(f"{base}/datasets/{fid}/cases").json()["data"]
    copied_questions = client.get(f"{base}/datasets/{copied}/cases").json()["data"]
    assert {c["question"]: c["split"] for c in original_questions} == {
        c["question"]: c["split"] for c in copied_questions
    }
    assert "FINAL_TEST_USED" in codes(pf(client, pid, dataset_id=copied, split="test", confirm_final=True))
    assert client.get(f"{base}/datasets/{copied}").json()["data"]["final_test"]["state"] == "exposed"


def test_final_reservation_consumed_even_if_queued_cancelled(client: TestClient, app):
    pid, did = setup(client, app)
    base = f"/api/v1/projects/{pid}"
    fid = client.post(f"{base}/datasets/{did}:freeze").json()["data"]["frozen"]["id"]
    body = {"dataset_id": fid, "split": "test", "confirm_final": True}
    first = client.post(f"{base}/evaluations", json=body)
    assert first.status_code == 202
    jid = first.json()["data"]["job_id"]
    assert client.post(f"{base}/evaluations", json=body).status_code == 409
    assert client.post(f"/api/v1/jobs/{jid}:cancel").is_success
    assert client.post(f"/api/v1/jobs/{jid}:retry").status_code == 409
    assert "FINAL_TEST_USED" in codes(pf(client, pid, **body))


def test_concurrent_final_admission_only_one_job(client: TestClient, app):
    pid, did = setup(client, app)
    base = f"/api/v1/projects/{pid}"
    fid = client.post(f"{base}/datasets/{did}:freeze").json()["data"]["frozen"]["id"]
    body = {"dataset_id": fid, "split": "test", "confirm_final": True}
    barrier = Barrier(2)

    def submit():
        with TestClient(app) as worker:
            barrier.wait(timeout=15)
            return worker.post(f"{base}/evaluations", json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(submit), pool.submit(submit)
        responses = [a.result(timeout=30), b.result(timeout=30)]
    assert sorted(r.status_code for r in responses) == [202, 409]
    winner = next(r.json()["data"] for r in responses if r.status_code == 202)
    assert client.get(f"{base}/datasets/{fid}").json()["data"]["final_test"]["evaluation_id"] == winner["evaluation_id"]


def test_concurrent_eval_retry_only_one_successor(client: TestClient, app):
    pid, did = setup(client, app)
    base = f"/api/v1/projects/{pid}"
    response = client.post(f"{base}/evaluations", json={"dataset_id": did, "split": "dev"})
    assert response.status_code == 202, response.text
    original = response.json()["data"]
    jid, eid = original["job_id"], original["evaluation_id"]
    assert client.post(f"/api/v1/jobs/{jid}:cancel").is_success
    barrier = Barrier(2)

    def retry():
        with TestClient(app) as worker:
            barrier.wait(timeout=15)
            return worker.post(f"/api/v1/jobs/{jid}:retry")

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(retry), pool.submit(retry)
        responses = [a.result(timeout=30), b.result(timeout=30)]
    assert sum(r.is_success for r in responses) == 1
    assert sum(r.status_code == 409 for r in responses) == 1
    drain(app)
    sm = client.get(f"{base}/evaluations/{eid}").json()["data"]
    assert sm["job_id"] != jid
    assert sm["executed"] == sm["total"] > 0
    assert client.post(f"/api/v1/jobs/{jid}:retry").status_code == 409


def test_conversation_group_evaluation_has_turn_denominators(client: TestClient, app):
    pid, did = setup(client, app, split_cases=False)
    base = f"/api/v1/projects/{pid}"
    cases = client.get(f"{base}/datasets/{did}/cases").json()["data"]
    for c in cases[:2]:
        response = client.patch(f"{base}/cases/{c['id']}", json={"group_id": "conversation-a"})
        assert response.is_success, response.text
    for c in cases[2:4]:
        response = client.patch(f"{base}/cases/{c['id']}", json={"group_id": "conversation-b"})
        assert response.is_success, response.text
    spec = plsvc.guided_template(embedder="hash")
    spec["nodes"].append({"id": "ctx", "type": "query.context", "params": {"max_turns": 2}})
    spec["edges"] = [["ctx", b] if a == "q" else [a, b] for a, b in spec["edges"]]
    spec["edges"].append(["q", "ctx"])
    spec["lanes"]["online"].append("ctx")
    assert client.put(f"{base}/pipelines/default/draft", json=spec).is_success
    version = client.post(f"{base}/pipelines/default/versions", json={}).json()["data"]["id"]
    sm = run_eval(client, app, pid, dataset_id=did, version_id=version)
    assert [(t["turn"], t["n"]) for t in sm["by_turn"]] == [(1, 2), (2, 2)]
    assert sm["executed"] == sm["total"] == len(cases)


def test_remote_checkpoint_resumes_actual_retrieval(client: TestClient, app):
    from sqlalchemy import select

    from rag_studio.application import remote_jobs
    from rag_studio.storage.models_data import CaseResultRow, JobCheckpointRow

    pid, did = setup(client, app, answer=False, split_cases=False)
    response = client.post(f"/api/v1/projects/{pid}/evaluations", json={"dataset_id": did, "mode": "retrieve"})
    assert response.status_code == 202, response.text
    eid = response.json()["data"]["evaluation_id"]
    jid = response.json()["data"]["job_id"]
    next_step = remote_jobs.advance(app.state.db, app.state.files, jid)
    assert next_step["done"] == 1
    with app.state.db.session() as s:
        assert len(list(s.scalars(select(JobCheckpointRow).where(JobCheckpointRow.job_id == jid)))) == 1
    for i in range(2, 21):
        next_step = remote_jobs.advance(app.state.db, app.state.files, jid)
        assert next_step["done"] == i
    assert next_step["status"] == "succeeded"
    assert remote_jobs.advance(app.state.db, app.state.files, jid)["status"] == "succeeded"
    with app.state.db.session() as s:
        rows = list(s.scalars(select(CaseResultRow).where(CaseResultRow.evaluation_id == eid)))
        assert len(rows) == len({r.case_id for r in rows}) == 20
    report = client.get(f"/api/v1/projects/{pid}/evaluations/{eid}").json()["data"]
    assert report["executed"] == 20 and report["partial"] is False


def test_remote_cancel_preserves_partial_result(client: TestClient, app):
    from rag_studio.application import remote_jobs

    pid, did = setup(client, app, answer=False, split_cases=False)
    response = client.post(f"/api/v1/projects/{pid}/evaluations", json={"dataset_id": did, "mode": "retrieve"})
    assert response.status_code == 202, response.text
    eid = response.json()["data"]["evaluation_id"]
    jid = response.json()["data"]["job_id"]
    assert remote_jobs.advance(app.state.db, app.state.files, jid)["done"] == 1
    assert client.post(f"/api/v1/jobs/{jid}:cancel").is_success
    assert remote_jobs.advance(app.state.db, app.state.files, jid)["status"] == "cancelled"
    result = client.get(f"/api/v1/projects/{pid}/evaluations/{eid}").json()["data"]
    assert result["executed"] == 1 and result["partial"] is True
    assert result["ended_at"] is not None


def test_remote_interrupted_case_rolls_back_and_resumes(client: TestClient, app, monkeypatch: pytest.MonkeyPatch):
    from sqlalchemy import select

    from rag_studio.application import remote_jobs
    from rag_studio.storage.models_data import CaseResultRow, JobCheckpointRow

    pid, did = setup(client, app, answer=False, split_cases=False)
    response = client.post(f"/api/v1/projects/{pid}/evaluations", json={"dataset_id": did, "mode": "retrieve"})
    assert response.status_code == 202, response.text
    eid, jid = (response.json()["data"][k] for k in ("evaluation_id", "job_id"))
    assert remote_jobs.advance(app.state.db, app.state.files, jid)["done"] == 1
    original = evsvc.run_case

    def interrupted(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fixture interruption before commit")

    with monkeypatch.context() as patch:
        patch.setattr(evsvc, "run_case", interrupted)
        with pytest.raises(RuntimeError, match="fixture interruption"):
            remote_jobs.advance(app.state.db, app.state.files, jid)
    with app.state.db.session() as s:
        assert len(list(s.scalars(select(CaseResultRow).where(CaseResultRow.evaluation_id == eid)))) == 1
        assert len(list(s.scalars(select(JobCheckpointRow).where(JobCheckpointRow.job_id == jid)))) == 1
    assert remote_jobs.advance(app.state.db, app.state.files, jid)["done"] == 2
    with app.state.db.session() as s:
        rows = list(s.scalars(select(CaseResultRow).where(CaseResultRow.evaluation_id == eid)))
        assert len(rows) == len({row.case_id for row in rows}) == 2


def test_internal_answer_text_metrics(client: TestClient, app):
    pid, did = setup(client, app, split_cases=False)
    base = f"/api/v1/projects/{pid}"
    cases = client.get(f"{base}/datasets/{did}/cases").json()["data"]
    one = next(c for c in cases if c["answerable"])
    r = client.patch(f"{base}/cases/{one['id']}", json={"reference_answer": "검수 정답"})
    assert r.is_success, r.text
    result = run_eval(client, app, pid, dataset_id=did, mode="answer")
    assert result["metrics"]["answer_exact_match"]["n"] == result["total"]
    assert result["metrics"]["answer_exact_match"]["eligible"] == 1
    assert result["metrics"]["answer_char_f1"]["eligible"] == 1


def test_repeat_preserves_conditions_and_improvement_candidates(client: TestClient, app):
    pid, did = setup(client, app, answer=False)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    original = run_eval(
        client,
        app,
        pid,
        dataset_id=did,
        split="dev",
        k=3,
        metrics=["recall", "ndcg"],
        limits={"timeout_s": 41, "max_cost": 0},
    )
    repeat = pf(client, pid, repeat_of=original["id"], version_id=original["conditions"]["target"], k=99)
    assert not repeat["blockers"], repeat
    for key in ("dataset_id", "split", "snapshot_id", "mode", "k", "metrics", "limits", "judge"):
        assert repeat["conditions"][key] == original["conditions"][key]
    again = run_eval(client, app, pid, repeat_of=original["id"], version_id=original["conditions"]["target"])
    assert original["id"] in again["comparable_with"]
    rows = client.get(f"{base}/evaluations/{original['id']}/cases").json()["data"]
    assert rows
    assert client.post(
        f"{base}/evaluations/{original['id']}/cases/{rows[0]['id']}/diagnosis",
        json={"confirmed_cause": "rank_low", "note": "순위 저하 확인"},
    ).is_success
    path = f"{base}/evaluations/{original['id']}/improvement"
    r = client.get(path)
    assert r.is_success, r.text
    plan = r.json()["data"]
    assert plan["k"] == 3 and plan["metrics"] == ["recall", "ndcg"]
    baseline = plan["candidates"][0]["spec"]
    for candidate in plan["candidates"][1:]:
        changed = [
            (a["id"], key)
            for a, b in zip(baseline["nodes"], candidate["spec"]["nodes"], strict=True)
            for key in set(a["params"]) | set(b["params"])
            if a["params"].get(key) != b["params"].get(key)
        ]
        assert changed == [(plan["node"], plan["parameter"])]
    assert client.post(path, json={"confirmed": True, "plan_hash": "stale"}).status_code == 409
    result = client.post(path, json={"confirmed": True, "plan_hash": plan["plan_hash"]})
    assert result.status_code == 202, result.text
    drain(app)
    experiment = client.get(f"{base}/experiments/{result.json()['data']['experiment_id']}").json()["data"]
    assert experiment


def test_answer_improvement_preserves_answer_mode(client: TestClient, app):
    pid, did = setup(client, app, answer=True)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    original = run_eval(
        client,
        app,
        pid,
        dataset_id=did,
        split="dev",
        mode="answer",
        k=3,
        metrics=["recall", "abstention_accuracy"],
    )
    rows = client.get(f"{base}/evaluations/{original['id']}/cases").json()["data"]
    assert client.post(
        f"{base}/evaluations/{original['id']}/cases/{rows[0]['id']}/diagnosis",
        json={"confirmed_cause": "abstain_wrong"},
    ).is_success
    path = f"{base}/evaluations/{original['id']}/improvement"
    r = client.get(path)
    assert r.is_success, r.text
    plan = r.json()["data"]
    assert plan["mode"] == "answer" and plan["node"] == "ans"
    assert plan["parameter"] == "min_overlap"
    r = client.post(path, json={"confirmed": True, "plan_hash": plan["plan_hash"]})
    assert r.status_code == 202, r.text
    drain(app)
    result = client.get(f"{base}/experiments/{r.json()['data']['experiment_id']}").json()["data"]
    assert result["fixed"]["mode"] == "answer"
    assert result["fixed"]["metrics"] == ["recall", "abstention_accuracy"]
    assert len(result["candidates"]) == len(plan["candidates"])


def test_local_llm_improvement_runs_without_paid_calls(client: TestClient, app, monkeypatch):
    pid, did = setup(client, app, answer=False, activate=False)
    base = f"/api/v1/projects/{pid}"
    spec = plsvc.guided_template(embedder="hash")
    spec["nodes"].append({"id": "ans", "type": "answer.llm", "params": {"provider_id": "ollama", "model": "fixture"}})
    spec["edges"] += [["q", "ans"], ["fuse", "ans"]]
    spec["lanes"]["online"].append("ans")
    assert client.put(f"{base}/pipelines/default/draft", json=spec).is_success
    vid = client.post(f"{base}/pipelines/default/versions", json={}).json()["data"]["id"]
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.host)
        return httpx.Response(
            200,
            json={"message": {"content": "근거에 따른 답변 [1]"}, "prompt_eval_count": 9, "eval_count": 3},
        )

    monkeypatch.setattr(qsvc, "TRANSPORT", httpx.MockTransport(handler))
    original = run_eval(
        client,
        app,
        pid,
        dataset_id=did,
        version_id=vid,
        split="dev",
        mode="answer",
        metrics=["recall", "abstention_accuracy"],
        limits={"max_cost": 0},
    )
    rows = client.get(f"{base}/evaluations/{original['id']}/cases").json()["data"]
    assert client.post(
        f"{base}/evaluations/{original['id']}/cases/{rows[0]['id']}/diagnosis",
        json={"confirmed_cause": "generation_error"},
    ).is_success
    path = f"{base}/evaluations/{original['id']}/improvement"
    r = client.get(path)
    assert r.is_success, r.text
    plan = r.json()["data"]
    assert plan["parameter"] == "evidence_k" and plan["approved_providers"]["ollama"]["kind"] == "ollama"
    prompt = client.get(path, params={"strategy": "prompt"}).json()["data"]
    assert prompt["parameter"] == "prompt_profile"
    assert len(prompt["candidates"]) == 2
    a, b = (item["spec"] for item in prompt["candidates"])
    assert a["edges"] == b["edges"] and a["lanes"] == b["lanes"]
    assert a["nodes"][:-1] == b["nodes"][:-1]
    assert b["nodes"][-1]["params"]["prompt_profile"] == "grounded"
    before = len(calls)
    assert client.post(
        f"{base}/evaluations/{original['id']}/cases/{rows[0]['id']}/diagnosis",
        json={"confirmed_cause": "system_error"},
    ).is_success
    blocked = client.get(path, params={"strategy": "auto"})
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "IMPROVEMENT_REVIEW_REQUIRED"
    assert len(calls) == before
    assert client.post(
        f"{base}/evaluations/{original['id']}/cases/{rows[0]['id']}/diagnosis",
        json={"confirmed_cause": "generation_error"},
    ).is_success
    r = client.post(path, json={"confirmed": True, "plan_hash": plan["plan_hash"]})
    assert r.status_code == 202, r.text
    drain(app)
    result = client.get(f"{base}/experiments/{r.json()['data']['experiment_id']}").json()["data"]
    assert len(result["candidates"]) == len(plan["candidates"])
    assert len(calls) > before and set(calls) == {"127.0.0.1"}


def test_architecture_improvement_keeps_dev_and_source(client: TestClient, app):
    pid, did = setup(client, app, answer=False)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    original = run_eval(client, app, pid, dataset_id=did, split="dev", k=3, metrics=["recall", "ndcg"])
    path = f"{base}/evaluations/{original['id']}/improvement"
    r = client.get(path, params={"strategy": "architecture"})
    assert r.is_success, r.text
    plan = r.json()["data"]
    assert len(plan["candidates"]) >= 2
    r = client.post(path, json={"confirmed": True, "plan_hash": plan["plan_hash"], "strategy": "architecture"})
    assert r.status_code == 202, r.text
    drain(app)
    result = client.get(f"{base}/experiments/{r.json()['data']['experiment_id']}").json()["data"]
    assert len(result["candidates"]) == len(plan["candidates"])
    assert result["fixed"]["k"] == 3
    assert result["fixed"]["snapshot_id"] == plan["snapshot_id"]
    assert all(c["status"] == "succeeded" for c in result["candidates"])


def test_chunk_improvement_keeps_default_snapshot_and_revisions(client: TestClient, app):
    pid, did = setup(client, app, answer=False)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    original = run_eval(client, app, pid, dataset_id=did, split="dev", k=3, metrics=["recall", "ndcg"])
    path = f"{base}/evaluations/{original['id']}/improvement"
    r = client.get(path, params={"strategy": "chunking"})
    assert r.is_success, r.text
    plan = r.json()["data"]
    assert len(plan["candidates"]) >= 2
    r = client.post(path, json={"confirmed": True, "plan_hash": plan["plan_hash"], "strategy": "chunking"})
    assert r.status_code == 202, r.text
    drain(app)
    result = client.get(f"{base}/experiments/{r.json()['data']['experiment_id']}").json()["data"]
    ids = result["fixed"]["chunking_snapshots"]
    assert len(set(ids)) == len(plan["candidates"])
    assert len(result["candidates"]) == len(ids)
    assert all(c["status"] == "succeeded" for c in result["candidates"])
    snapshots = client.get(f"{base}/snapshots").json()["data"]
    assert snapshots[0]["id"] == original["conditions"]["snapshot_id"]
    assert all(s["revision_ids"] == plan["revision_ids"] for s in snapshots if s["id"] in ids)
    assert sum(s["experimental"] for s in snapshots if s["id"] in ids) == len(ids) - 1
    repeat = pf(client, pid, repeat_of=original["id"], version_id=original["conditions"]["target"])
    assert not repeat["blockers"], repeat


def test_paid_improvement_approval_and_group_limit(client: TestClient, app, monkeypatch):
    pid, did = setup(client, app, answer=False, activate=False)
    base = f"/api/v1/projects/{pid}"
    spec = plsvc.guided_template(embedder="hash")
    spec["nodes"].append(
        {"id": "ans", "type": "answer.llm", "params": {"provider_id": "ext", "model": "gpt-x", "max_tokens": 100}}
    )
    spec["edges"] += [["q", "ans"], ["fuse", "ans"]]
    spec["lanes"]["online"].append("ans")
    assert client.put(f"{base}/pipelines/default/draft", json=spec).is_success
    vid = client.post(f"{base}/pipelines/default/versions", json={}).json()["data"]["id"]
    monkeypatch.setenv("RS_EXT_KEY", "test-only")
    ext = {"id": "ext", "kind": "openai_compat", "base_url": "https://api.example.com", "api_key_env": "RS_EXT_KEY"}
    assert client.patch("/api/v1/settings/providers", json={"items": [ext]}).is_success
    assert client.patch("/api/v1/settings/security", json={"external_transfer": "ask"}).is_success
    assert client.patch("/api/v1/settings/budget", json={"app_limit": 5000}).is_success
    assert client.patch(base, json={"budget_limit": 3000}).is_success
    price = {"provider_kind": "openai_compat", "model": "gpt-x", "input_per_1k": 1.0, "output_per_1k": 4.0}
    assert client.patch("/api/v1/settings/pricing", json={"items": [price | {"updated_at": "2026-12-01"}]}).is_success
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "근거에 따른 답변 [1]"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10},
            },
        )

    monkeypatch.setattr(qsvc, "TRANSPORT", httpx.MockTransport(handler))
    original = run_eval(
        client,
        app,
        pid,
        dataset_id=did,
        version_id=vid,
        split="dev",
        mode="answer",
        metrics=["recall", "abstention_accuracy"],
        confirm_cost=True,
    )
    path = f"{base}/evaluations/{original['id']}/improvement"
    rows = client.get(f"{base}/evaluations/{original['id']}/cases").json()["data"]
    assert client.post(
        f"{base}/evaluations/{original['id']}/cases/{rows[0]['id']}/diagnosis",
        json={"confirmed_cause": "generation_error"},
    ).is_success
    before = len(calls)
    assert not client.get(path).is_success
    r = client.get(path, params={"max_cost": 500})
    assert r.is_success, r.text
    plan = r.json()["data"]
    assert plan["approval"]["paid"] and plan["approval"]["max_total"] == 500
    body = {"confirmed": True, "plan_hash": plan["plan_hash"], "max_cost": 500}
    assert client.post(path, json=body).status_code == 409
    assert len(calls) == before
    body["confirm_paid"] = True
    r = client.post(path, json=body)
    assert r.status_code == 202, r.text
    duplicate = client.post(path, json=body)
    assert duplicate.json()["data"]["experiment_id"] == r.json()["data"]["experiment_id"]
    drain(app)
    result = client.get(f"{base}/experiments/{r.json()['data']['experiment_id']}").json()["data"]
    assert len(result["candidates"]) == len(plan["candidates"])
    assert result["approval"]["settled_est"] > 0 and result["approval"]["settled_est"] <= 500
    assert len(calls) > before


def test_execution_cache_opt_in_keeps_quality_and_separates_comparison(client: TestClient, app):
    pid, did = setup(client, app, split_cases=False)
    cold = run_eval(client, app, pid, dataset_id=did, mode="answer", k=5)
    cached = run_eval(client, app, pid, dataset_id=did, mode="answer", k=5, execution_cache=True)
    assert cached["metrics"] == cold["metrics"]
    assert cached["execution"]["cache_enabled"] is True
    assert cached["execution"]["cache"]["misses"] > 0
    assert cached["execution"]["remaining"] == 0 and cached["execution"]["eta_s"] == 0
    assert cold["id"] not in cached["comparable_with"]
    assert "CACHE_NOT_ALLOWED" in codes(pf(client, pid, dataset_id=did, split="test", execution_cache=True))
    for item in cached["diagnostic_priorities"]:
        assert item["count"] == cached["failures"][item["cause"]]["count"]
        assert item["case_result_ids"]


def test_eval_case_cache_reuses_exact_operations(client: TestClient, app):
    pid, _ = setup(client, app, split_cases=False)
    cache = ExecutionCache()
    with app.state.db.session() as s:
        first = qsvc.run_query(
            s, app.state.files, pid, "연차 휴가 기준은?", mode="answer", kind="eval_case", execution_cache=cache
        )
        second = qsvc.run_query(
            s, app.state.files, pid, "연차 휴가 기준은?", mode="answer", kind="eval_case", execution_cache=cache
        )
    assert second["execution_cache"]["hits"] > 0
    assert second["execution_cache"]["misses"] == 0
    for key in ("answer", "answer_status", "citations"):
        assert second["run"][key] == first["run"][key]
    assert [st["candidates"] for st in second["run"]["stages"]] == [st["candidates"] for st in first["run"]["stages"]]


def test_evaluation_input_changes_are_blocked_and_history_preserved(client: TestClient, app):
    pid, did = setup(client, app, split_cases=False)
    base = f"/api/v1/projects/{pid}"
    original = run_eval(client, app, pid, dataset_id=did)
    cases = client.get(f"{base}/datasets/{did}/cases").json()["data"]
    case = cases[0]
    rows = client.get(f"{base}/evaluations/{original['id']}/cases").json()["data"]
    old = next(row for row in rows if row["case_id"] == case["id"])
    pending = client.post(f"{base}/evaluations", json={"dataset_id": did}).json()["data"]
    changed_question = case["question"] + " 변경된 질문"
    assert client.patch(f"{base}/cases/{case['id']}", json={"question": changed_question}).is_success
    drain(app)
    job = client.get(f"/api/v1/jobs/{pending['job_id']}").json()["data"]
    assert job["status"] in ("partial", "failed")
    assert job["error"]["code"] == "EVAL_CASE_CHANGED"
    assert job["error"]["retryable"] is False
    detail = client.get(f"{base}/evaluations/{original['id']}/cases/{old['id']}").json()["data"]
    assert detail["question"] == case["question"]
    latest = run_eval(client, app, pid, dataset_id=did)
    assert original["id"] not in latest["comparable_with"]
    regression = client.post(f"{base}/regression", json={"baseline_id": original["id"], "candidate_id": latest["id"]})
    assert regression.status_code == 409


def test_persistent_search_cache_across_jobs_preserves_scores(client: TestClient, app):
    pid, did = setup(client, app, split_cases=False)
    config = {"dataset_id": did, "mode": "retrieve", "k": 5}
    first = run_eval(client, app, pid, **config, execution_cache=True, execution_cache_persistent=True)
    second = run_eval(client, app, pid, **config, execution_cache=True, execution_cache_persistent=True)
    assert first["metrics"] == second["metrics"]
    assert second["execution"]["persistent_cache"] is True
    assert second["execution"]["cache"]["hits"] > 0
    assert second["execution"]["cache"]["misses"] == 0
    assert app.state.files.exists(pid, "cache/search-v1.json")
    assert first["id"] in second["comparable_with"]
    normal = run_eval(client, app, pid, **config, execution_cache=True)
    assert second["id"] not in normal["comparable_with"]
    assert "CACHE_NOT_ALLOWED" in codes(pf(client, pid, dataset_id=did, execution_cache_persistent=True))
    weighted = client.post(
        f"/api/v1/projects/{pid}/evaluations/{second['id']}/composite-score",
        json={"weights": {"ndcg": 70, "recall": 30}},
    )
    assert weighted.is_success
    expected = second["metrics"]["ndcg"]["value"] * 70 + second["metrics"]["recall"]["value"] * 30
    assert weighted.json()["data"]["weighted_proxy"] == pytest.approx(expected)


def test_cycle_requires_full_locked_dev_and_never_activates(client: TestClient, app):
    pid, did = setup(client, app, answer=False)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    original = run_eval(client, app, pid, dataset_id=did, split="dev", k=3)
    path = f"{base}/evaluations/{original['id']}/improvement-cycle"
    assert client.post(path, json={}).status_code == 422
    assert client.post(path, json={"confirmed": True, "max_rounds": 4}).status_code == 422
    response = client.post(path, json={"confirmed": True, "max_rounds": 1, "max_evaluations": 4})
    assert response.status_code == 202, response.text
    first = response.json()["data"]
    assert client.post(path, json={"confirmed": True}).status_code == 409
    duplicate = client.post(path, json={"confirmed": True, "max_rounds": 1, "max_evaluations": 4})
    assert duplicate.json()["data"]["id"] == first["id"]
    drain(app)
    result = client.get(path).json()["data"]
    assert result["status"] == "completed", result
    assert result["used_evaluations"] <= 4 and len(result["rounds"]) <= 1
    assert result["source_version"] == original["conditions"]["target"]
    with app.state.db.session() as s:
        assert plsvc.get_pipeline(s, pid).active_version_id == original["conditions"]["target"]


def test_cycle_falls_back_to_architecture_without_regression(client: TestClient, app):
    pid, did = setup(client, app, answer=False)
    base = f"/api/v1/projects/{pid}"
    assert client.post(f"{base}/datasets/{did}:freeze").is_success
    original = run_eval(client, app, pid, dataset_id=did, split="dev", k=3)
    path = f"{base}/evaluations/{original['id']}/improvement-cycle"
    response = client.post(path, json={"confirmed": True, "max_rounds": 3, "max_evaluations": 12})
    assert response.status_code == 202, response.text
    drain(app)
    result = client.get(path).json()["data"]
    assert result["status"] == "completed", result
    assert result["used_evaluations"] <= 12
    assert len(result["rounds"]) <= 3
    tried = [(row["base_evaluation"], row["strategy"]) for row in result["rounds"]]
    assert len(tried) == len(set(tried))
    for row in result["rounds"]:
        for candidate in row["candidates"]:
            if candidate["accepted"]:
                assert candidate["gate"]["passed"] and candidate["origin_gate"]["passed"]
    with app.state.db.session() as session:
        assert plsvc.get_pipeline(session, pid).active_version_id == original["conditions"]["target"]
