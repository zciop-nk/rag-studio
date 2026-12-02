"""G03·ST07: 재사용 가능한 PipelineSpec 사본. 프로젝트 원문·실행 결과·비밀 참조는 저장하지 않는다."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import DomainError, NotFoundError
from ..runtime.nodes import validate_spec
from ..secret_patterns import PATTERNS
from ..storage.db import AppSetting, Project
from ..storage.models_data import Dataset, EvaluationRow, Job, Pipeline, PipelineVersion
from . import evaluations, jobs, pipelines, projects

DEFAULT = "builtin-bm25"
PREFIX = "tpl_"


def builtins() -> list[dict[str, Any]]:
    hybrid = pipelines.guided_template()
    bm = copy.deepcopy(hybrid)
    remove = {"dense_idx", "dense", "fuse"}
    bm["nodes"] = [n for n in bm["nodes"] if n["id"] not in remove]
    bm["edges"] = [e for e in bm["edges"] if not remove.intersection(e)]
    bm["lanes"] = {k: [n for n in v if n not in remove] for k, v in bm["lanes"].items()}
    return [
        {"id": DEFAULT, "name": "BM25만", "purpose": "모델 설치 없이 키워드 검색부터 시작", "spec": bm},
        {"id": "builtin-hybrid", "name": "BM25 + Dense", "purpose": "키워드와 의미 검색을 결합", "spec": hybrid},
    ]


def portable(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    spec = pipelines.parse_spec(raw)
    issues = validate_spec(spec)
    if issues:
        raise DomainError(
            "SPEC_INVALID", "검증된 구성만 템플릿으로 저장할 수 있어요", status_code=422, details={"issues": issues}
        )
    clean = spec.model_dump(mode="json")
    warnings = []
    for node in clean["nodes"]:
        p = node["params"]
        if node["type"] == "source.snapshot" and p.get("snapshot_id"):
            p["snapshot_id"] = ""
            warnings.append("원본 스냅샷 연결을 비웠어요.")
        if node["type"] == "filter.temporal" and (p.get("validity") or p.get("reference_date")):
            p["validity"] = {}
            p["reference_date"] = ""
            warnings.append("원본 리비전 유효기간과 기준일을 비웠어요.")
        if node["type"] == "filter.meta" and p.get("expr"):
            p["expr"] = {}
            warnings.append("원본 문서별 메타데이터 필터를 비웠어요.")
        if node["type"] == "answer.llm" and p.get("provider_id", "ollama") != "ollama":
            p["provider_id"] = "ollama"
            p["model"] = "qwen2.5:7b"
            warnings.append("외부 제공자 참조를 제거하고 로컬 모델 기본값으로 바꿨어요.")
    raw_text = json.dumps(clean, ensure_ascii=False)
    if any(pattern.search(raw_text) for pattern in PATTERNS.values()):
        raise DomainError("TEMPLATE_SECRET", "비밀값이 포함된 구성은 저장할 수 없어요", status_code=422)
    return clean, warnings


def _out(s: Session, data: dict[str, Any]) -> dict[str, Any]:
    spec = data["spec"]
    dense = sorted(
        {n["params"].get("embedder", "onnx.e5_small_q8") for n in spec["nodes"] if n["type"] == "index.dense"}
    )
    llm = sorted({n["params"].get("model", "qwen2.5:7b") for n in spec["nodes"] if n["type"] == "answer.llm"})
    return {
        **data,
        "config_hash": pipelines.parse_spec(spec).config_hash(),
        "required_models": dense + llm,
        "cost_est": None if llm else 0,
        "use_count": sum(
            p.settings.get("template_id") == data["id"] for p in s.scalars(select(Project)) if p.deleted_at is None
        ),
        "recorded_metrics": data.get("recorded_metrics"),
        "source": data.get("source", "기본 제공"),
        "warnings": data.get("warnings", []),
    }


def get(s: Session, tid: str) -> dict[str, Any]:
    for b in builtins():
        if b["id"] == tid:
            return _out(s, b)
    row = s.get(AppSetting, tid) if tid.startswith(PREFIX) else None
    if row is None:
        raise NotFoundError("템플릿")
    return _out(s, row.value)


def list_templates(s: Session) -> list[dict[str, Any]]:
    custom = s.scalars(
        select(AppSetting)
        .where(AppSetting.section.startswith(PREFIX, autoescape=True))
        .order_by(AppSetting.updated_at.desc())
    )
    return [_out(s, b) for b in builtins()] + [_out(s, row.value) for row in custom]


def default_id(s: Session) -> str:
    row = s.get(AppSetting, "default_template")
    return str(row.value["id"]) if row else DEFAULT


def set_default(s: Session, tid: str) -> dict[str, Any]:
    result = get(s, tid)
    row = s.get(AppSetting, "default_template")
    if row is None:
        s.add(AppSetting(section="default_template", value={"id": tid}))
    else:
        row.value = {"id": tid}
    return result


def _check_text(name: str, purpose: str) -> None:
    if any(p.search(name + purpose) for p in PATTERNS.values()):
        raise DomainError("TEMPLATE_SECRET", "비밀값을 이름이나 용도에 넣지 마세요", status_code=422)


def create(
    s: Session,
    name: str,
    purpose: str,
    raw: dict[str, Any],
    *,
    source: str = "JSON 가져오기",
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _check_text(name, purpose)
    spec, warnings = portable(raw)
    if metrics and any(p.search(json.dumps(metrics, ensure_ascii=False)) for p in PATTERNS.values()):
        metrics = None
    tid = jobs.new_id("tpl")
    data = {
        "id": tid,
        "name": name,
        "purpose": purpose,
        "spec": spec,
        "source": source,
        "warnings": warnings,
        "recorded_metrics": metrics,
        "created_at": datetime.now(UTC).isoformat(),
    }
    s.add(AppSetting(section=tid, value=data))
    s.flush()
    return _out(s, data)


def from_version(s: Session, pid: str, vid: str, name: str, purpose: str) -> dict[str, Any]:
    projects.get_project(s, pid)
    v = s.get(PipelineVersion, vid)
    if v is None or v.project_id != pid:
        raise NotFoundError("버전")
    metrics = None
    for ev in s.scalars(
        select(EvaluationRow)
        .where(
            EvaluationRow.project_id == pid,
            EvaluationRow.target == vid,
            EvaluationRow.config_hash == v.config_hash,
            EvaluationRow.ended_at.is_not(None),
        )
        .order_by(EvaluationRow.ended_at.desc())
    ):
        job = s.get(Job, ev.job_id) if ev.job_id else None
        ds = s.get(Dataset, ev.dataset_id)
        if not job or job.status != "succeeded" or not ds or ds.project_id != pid:
            continue
        report = evaluations.summary(s, ev)
        if report["partial"]:
            continue
        m = report["metrics"].get("recall")
        if m and m["value"] is not None:
            metrics = {
                "metric": "recall",
                "value": m["value"],
                "eligible": m["eligible"],
                "n": m["n"],
                "dataset": ds.name,
                "version": ds.version,
                "split": ev.split,
                "k": ev.k,
            }
            break
    return create(s, name, purpose, v.spec, source=f"저장 버전 v{v.seq}", metrics=metrics)


def seed_pipeline(s: Session, pid: str, raw: dict[str, Any]) -> Pipeline:
    p = Pipeline(
        id=jobs.new_id("pl"), project_id=pid, name=pipelines.DEFAULT_NAME, draft_spec=copy.deepcopy(raw), draft_etag=1
    )
    s.add(p)
    s.flush()
    return p


def apply(s: Session, tid: str, pid: str, etag: int) -> dict[str, Any]:
    t = get(s, tid)
    p = pipelines.put_draft(s, pid, "default", copy.deepcopy(t["spec"]), etag)
    project = projects.get_project(s, pid)
    project.settings = {**project.settings, "template_id": tid}
    s.flush()
    return pipelines.draft_out(p)
