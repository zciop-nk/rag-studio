"""P04-W 추천 및 G05 개념 도움말."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..application import learning, pipelines
from ..errors import DomainError
from .deps import db_session

router = APIRouter(prefix="/api/v1", tags=["learning"])
DB = Annotated[Session, Depends(db_session, scope="function")]


class RecommendationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: str | None = None
    profile: Literal["unknown", "low", "normal"] = "unknown"
    purpose: str = Field(default="", max_length=3000)
    task: Literal["auto", "technical", "temporal", "conversation", "complex", "semantic", "general"] = "auto"
    priority: Literal["balanced", "quality", "latency"] = "balanced"


class CompareInput(RecommendationInput):
    dataset_id: str
    split: Literal["dev", "train"] = "dev"


class ParameterInput(CompareInput):
    node_id: str
    parameter: str
    etag: int


@router.get("/glossary/{term}")
def glossary(term: str) -> dict[str, Any]:
    return {"data": learning.concept(term)}


@router.get("/projects/{pid}/insights")
def insights(pid: str, s: DB, term: str, evaluation_id: str | None = None) -> dict[str, Any]:
    return {"data": learning.insights(s, pid, term, evaluation_id)}


@router.post("/projects/{pid}/recommendations")
def recommendations(pid: str, s: DB, body: RecommendationInput) -> dict[str, Any]:
    rec = learning.recommend(s, pid, body.snapshot_id, body.profile, body.purpose, body.task, body.priority)
    return {"data": rec}


@router.post("/projects/{pid}/recommendations:experiment", status_code=202)
def compare_recommendations(pid: str, s: DB, body: CompareInput) -> dict[str, Any]:
    rec = learning.recommend(s, pid, body.snapshot_id, body.profile, body.purpose, body.task, body.priority)
    return {
        "data": learning.prepare_experiment(
            s, pid, body.dataset_id, body.split, rec["stats"]["snapshot_id"], rec["candidates"], "추천 구성 비교"
        )
    }


@router.post("/projects/{pid}/learning:experiment", status_code=202)
def compare_parameter(pid: str, s: DB, body: ParameterInput) -> dict[str, Any]:
    p = pipelines.get_pipeline(s, pid)
    if p.draft_etag != body.etag:
        raise DomainError("DRAFT_CONFLICT", "초안이 바뀌었어요. 저장한 뒤 다시 시도하세요", status_code=409)
    spec = pipelines.parse_spec(p.draft_spec)
    snap = pipelines.resolve_snapshot(s, pid, spec, body.snapshot_id)
    variants = learning.parameter_variants(p.draft_spec, body.node_id, body.parameter)
    return {
        "data": learning.prepare_experiment(
            s, pid, body.dataset_id, body.split, snap.id, variants, f"설정 비교: {body.parameter}"
        )
    }
