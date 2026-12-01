"""STEP 00 계약 테스트: fixture 검증·왕복·불변식·JSON Schema 동기화."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from rag_studio.domain import protocols
from rag_studio.domain.contracts import CONTRACT_DIR, render
from rag_studio.domain.schemas import (
    CONTRACT_MODELS,
    ErrorResponse,
    JobCheckpoint,
    Locator,
    MetricResult,
    MetricStatus,
    MetricValue,
    PipelineSpec,
    Run,
    display_metric,
)

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "contract"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- fixture 왕복


@pytest.mark.parametrize(
    ("model", "fixture"),
    [(PipelineSpec, "pipeline_spec_v1.json"), (Run, "run_query.json"), (ErrorResponse, "error_response.json")],
)
def test_fixture_roundtrip(model, fixture):
    raw = load(fixture)
    obj = model.model_validate(raw)
    again = model.model_validate_json(obj.model_dump_json())
    assert again == obj


def test_unknown_field_rejected():
    raw = load("run_query.json") | {"surprise": 1}
    with pytest.raises(ValidationError):
        Run.model_validate(raw)


# ---------------------------------------------------------------- PipelineSpec


def test_config_hash_independent_of_order():
    raw = load("pipeline_spec_v1.json")
    a = PipelineSpec.model_validate(raw)
    shuffled = raw | {"nodes": list(reversed(raw["nodes"])), "edges": list(reversed(raw["edges"]))}
    b = PipelineSpec.model_validate(shuffled)
    assert a.config_hash() == b.config_hash()
    assert len(a.config_hash()) == 64


def test_offline_hash_changes_only_with_offline_params():
    raw = load("pipeline_spec_v1.json")
    base = PipelineSpec.model_validate(raw)
    online_changed = json.loads(json.dumps(raw))
    online_changed["nodes"][5]["params"]["k"] = 20  # retrieve.hybrid (online)
    s2 = PipelineSpec.model_validate(online_changed)
    assert s2.config_hash("offline") == base.config_hash("offline")
    assert s2.config_hash("online") != base.config_hash("online")
    offline_changed = json.loads(json.dumps(raw))
    offline_changed["nodes"][1]["params"]["max_chars"] = 500  # chunk (offline) → 재색인 필요
    s3 = PipelineSpec.model_validate(offline_changed)
    assert s3.config_hash("offline") != base.config_hash("offline")


def test_cycle_rejected():
    raw = load("pipeline_spec_v1.json")
    raw["edges"].append(["ans", "q"])
    raw["edges"].append(["ret", "q"])
    with pytest.raises(ValidationError, match="순환"):
        PipelineSpec.model_validate(raw)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r["edges"].append(["src", "ghost"]),
        lambda r: r["nodes"].append({"id": "src", "type": "source.snapshot", "params": {}}),
        lambda r: r["lanes"]["online"].append("src"),
        lambda r: r["nodes"].append({"id": "bad", "type": "NotAType", "params": {}}),
    ],
)
def test_invalid_graph_rejected(mutate):
    raw = load("pipeline_spec_v1.json")
    mutate(raw)
    with pytest.raises(ValidationError):
        PipelineSpec.model_validate(raw)


def test_topological_order_respects_edges():
    spec = PipelineSpec.model_validate(load("pipeline_spec_v1.json"))
    order = spec.topological_order()
    for a, b in spec.edges:
        assert order.index(a) < order.index(b)


# ---------------------------------------------------------------- Locator


def loc(s: int, e: int, rev: str = "r1") -> Locator:
    return Locator(document_id="d1", revision_id=rev, page=1, char_start=s, char_end=e)


def test_locator_overlap_rules():
    gold = loc(100, 200)
    assert gold.matches(loc(199, 300))  # 1자 겹침 → 찾음
    assert not gold.matches(loc(200, 300))  # 끝 오프셋은 제외
    assert not gold.matches(loc(100, 200, rev="r2"))  # 다른 리비전
    assert gold.matches(loc(150, 400), min_ratio=0.5)
    assert not gold.matches(loc(180, 400), min_ratio=0.5)


def test_locator_invalid_range():
    with pytest.raises(ValidationError):
        loc(10, 10)


# ---------------------------------------------------------------- Run


def test_citation_validity_detects_forgery():
    run = Run.model_validate(load("run_query.json"))
    assert run.cited_chunk_ids_valid()
    raw = load("run_query.json")
    raw["citations"][0]["chunk_id"] = "chk_forged"
    assert not Run.model_validate(raw).cited_chunk_ids_valid()


def test_failed_run_needs_error():
    raw = load("run_query.json") | {"status": "failed"}
    with pytest.raises(ValidationError):
        Run.model_validate(raw)


def test_null_cost_cannot_be_estimate():
    raw = load("run_query.json") | {"cost_is_estimate": True}
    with pytest.raises(ValidationError):
        Run.model_validate(raw)


# ---------------------------------------------------------------- 지표 분모 (실패 0 vs N/A vs —)


def test_metric_value_rules():
    assert MetricValue.failed("timeout").value == 0.0
    with pytest.raises(ValidationError):
        MetricValue(status=MetricStatus.FAILED, value=None)
    with pytest.raises(ValidationError):
        MetricValue(status=MetricStatus.UNSUPPORTED, value=0.0)
    with pytest.raises(ValidationError):
        MetricValue(status=MetricStatus.SCORED)


def test_aggregate_denominators():
    vals = [
        MetricValue(status=MetricStatus.SCORED, value=1.0),
        MetricValue(status=MetricStatus.SCORED, value=0.5),
        MetricValue.failed("error"),
        MetricValue(status=MetricStatus.UNSUPPORTED),
        MetricValue(status=MetricStatus.EXCLUDED, reason="gold 없음"),
    ]
    r = MetricResult.aggregate("recall", vals, k=5)
    assert (r.n, r.eligible, r.scored, r.failed, r.unsupported, r.excluded) == (5, 3, 2, 1, 1, 1)
    assert r.value == pytest.approx(0.5)  # (1.0+0.5+0)/3 — 실패는 0점으로 분모 포함


def test_aggregate_all_unsupported_is_not_measured():
    r = MetricResult.aggregate("faithfulness", [MetricValue(status=MetricStatus.UNSUPPORTED)] * 3)
    assert r.value is None and r.eligible == 0
    assert display_metric(r.value) == "—"
    assert display_metric(None, supported=False) == "N/A"
    assert display_metric(0.0) == "0.000"


def test_metric_result_invariants():
    with pytest.raises(ValidationError):
        MetricResult(metric_id="m", value=0.5, n=3, eligible=2, scored=1, failed=0, unsupported=1, excluded=0)


# ---------------------------------------------------------------- Job 체크포인트


def test_checkpoint_result_key_idempotent():
    cp = JobCheckpoint(job_id="job_1", seq=3, cursor="doc_40", done_keys=["doc_1"], created_at=datetime.now(UTC))
    assert cp.result_key == "job_1:3"


# ---------------------------------------------------------------- JSON Schema 동기화


@pytest.mark.parametrize("name", list(CONTRACT_MODELS))
def test_contract_files_up_to_date(name):
    path = CONTRACT_DIR / f"{name}.schema.json"
    assert path.exists(), f"{path} 없음 — `uv run python -m rag_studio.domain.contracts` 실행"
    assert path.read_text(encoding="utf-8") == render(name), f"{name} 계약 파일이 모델과 다릅니다. 다시 생성하세요"


# ---------------------------------------------------------------- 인터페이스


def test_local_only_meta_default_false():
    m = protocols.AdapterMeta(name="bm25", license="Apache-2.0")
    assert m.local_only is False and m.paid is False
    assert protocols.Budget(limit=0).remaining == 0
