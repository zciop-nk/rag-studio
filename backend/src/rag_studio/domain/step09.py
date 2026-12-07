"""STEP 09 입력 계약. 탐색·연결의 범위와 상한을 API에서 먼저 제한한다."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SearchVariable(_Input):
    node_id: str = Field(min_length=1, max_length=64)
    parameter: str = Field(min_length=1, max_length=32)
    values: list[int | float] = Field(min_length=1, max_length=8)


class OptimizationInput(_Input):
    dataset_id: str
    version_id: str
    strategy: Literal["grid", "bayesian"] = "grid"
    space: list[SearchVariable] = Field(min_length=1, max_length=4)
    metric: Literal["ndcg", "recall", "mrr", "hit", "precision", "map"] = "ndcg"
    k: int = Field(default=5, ge=1, le=100)
    max_candidates: int = Field(default=16, ge=1, le=32)
    max_case_runs: int = Field(default=200, ge=1, le=10000)
    max_seconds: float = Field(default=120, gt=0, le=600)
    timeout_s: float = Field(default=30, gt=0, le=60)
    min_quality: float = Field(default=0, ge=0, le=1)
    max_p95_ms: float = Field(default=30000, gt=0, le=600000)
    max_cost: Literal[0] = 0  # 검색만: 유료 생성 및 판정을 지원하지 않는다.
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class ApprovalInput(_Input):
    candidate_id: str
    confirm: bool = Field(strict=True)


class ResponseMapping(_Input):
    answer_path: str | None = Field(default="answer", max_length=120)
    candidates_path: str | None = Field(default=None, max_length=120)
    status_path: str | None = Field(default=None, max_length=120)


class ConnectionInput(_Input):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=8, max_length=500)
    question_field: str = Field(default="question", pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    api_key_env: str | None = Field(default=None, pattern=r"^RS_EXT_RAG_[A-Z0-9_]{1,40}$")
    mapping: ResponseMapping = Field(default_factory=ResponseMapping)
    timeout_s: float = Field(default=20, gt=0, le=30)


class TestConnectionInput(_Input):
    question: str = Field(min_length=1, max_length=4000)
    confirm_external: bool = Field(default=False, strict=True)
    confirm_no_cost: bool = Field(default=False, strict=True)


class ExternalEvaluationInput(_Input):
    dataset_id: str
    repeat_of: str | None = None
    revision_label: str = Field(default="", max_length=100)
    split: Literal["dev", "train"] = "dev"
    k: int = Field(default=5, ge=1, le=100)
    confirm_external: bool = Field(default=False, strict=True)
    confirm_no_cost: bool = Field(default=False, strict=True)


class ImportInput(_Input):
    dataset_id: str
    repeat_of: str | None = None
    revision_label: str = Field(default="", max_length=100)
    split: Literal["dev", "train"] = "dev"
    k: int = Field(default=5, ge=1, le=100)
    mapping: ResponseMapping = Field(default_factory=ResponseMapping)
    text: str = Field(min_length=1, max_length=1000000)


class ScorerDomain(_Input):
    name: str = Field(min_length=1, max_length=80)
    qrels: str = Field(min_length=1, max_length=1000000)
    run: str = Field(max_length=1000000)
    corpus_ids: str | None = Field(default=None, min_length=1, max_length=1000000)


class OfficialScorerInput(_Input):
    benchmark: Literal["reteco"] = "reteco"
    subtrack: Literal["1a", "1b", "2a", "2c"]
    split: Literal["train", "dev"] = "dev"
    release: str = Field(min_length=1, max_length=80)
    domains: list[ScorerDomain] = Field(min_length=1, max_length=20)
