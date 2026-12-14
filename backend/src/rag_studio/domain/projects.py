"""프로젝트 API 모델(G01·G02·P01·P20)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Mode = Literal["build", "evaluate", "template"]
Language = Literal["ko", "en", "mixed"]
FORBIDDEN_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
NAME_MAX = 200


def clean_name(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("이름을 입력하세요")
    if len(v) > NAME_MAX:
        raise ValueError(f"이름은 {NAME_MAX}자 이하로 입력하세요")
    bad = sorted(set(FORBIDDEN_NAME.findall(v)))
    if bad:
        shown = " ".join(repr(c)[1:-1] for c in bad)
        raise ValueError(f"이름에 쓸 수 없는 문자가 있어요: {shown}")
    if v in (".", ".."):
        raise ValueError("이름으로 쓸 수 없어요")
    return v


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    modes: list[Mode] = Field(default_factory=lambda: ["build"], min_length=1)
    language: Language = "ko"
    budget_limit: float = Field(default=0.0, ge=0)
    template_id: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    modes: list[Mode] | None = Field(default=None, min_length=1)
    language: Language | None = None
    budget_limit: float | None = Field(default=None, ge=0)
    settings: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return None if v is None else clean_name(v)


class ProjectOut(BaseModel):
    id: str
    name: str
    modes: list[str]
    language: str
    budget_limit: float
    settings: dict[str, Any]
    is_sample: bool
    status: Literal["active", "archived", "deleted"]
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    deleted_at: datetime | None


class NameCheck(BaseModel):
    valid: bool
    duplicate: bool
    message: str | None


class NextAction(BaseModel):
    kind: str
    label: str
    reason: str
    href: str


class StageStatus(BaseModel):
    key: Literal["sources", "pipeline", "dataset", "evaluation", "export"]
    label: str
    status: Literal["done", "todo", "unavailable"]
    detail: str


class ChangeSummary(BaseModel):
    """마지막 평가 이후 변화. 같은 평가셋·split·스냅샷·k·지표 정의인 두 평가가 있을 때만 수치(comparable=True)."""

    comparable: bool
    sentence: str
    metric: str | None = None
    before: float | None = None
    after: float | None = None
    eligible_before: int | None = None
    eligible_after: int | None = None
    evaluation_ids: list[str] = []
    conditions: dict[str, Any] | None = None


class RecentJob(BaseModel):
    id: str
    kind: str
    status: str
    created_at: datetime


class ReadinessCheck(BaseModel):
    key: str
    label: str
    status: Literal["done", "todo", "unavailable"]
    detail: str
    href: str


class Overview(BaseModel):
    project: ProjectOut
    next_action: NextAction
    change_summary: str
    change: ChangeSummary
    stages: list[StageStatus]
    readiness: list[ReadinessCheck] = []
    source_count: int
    active_version: dict[str, Any] | None = None
    recent_jobs: list[RecentJob] = []
