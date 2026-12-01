"""앱 설정 읽기·부분 수정."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..domain.app_settings import SECTIONS, BudgetSettings
from ..errors import DomainError, NotFoundError
from ..storage.db import AppSetting


def get_section(s: Session, section: str) -> dict[str, Any]:
    model = SECTIONS.get(section)
    if model is None:
        raise NotFoundError("설정 영역")
    row = s.get(AppSetting, section)
    return model.model_validate(row.value if row else {}).model_dump()


def patch_section(s: Session, section: str, patch: dict[str, Any]) -> dict[str, Any]:
    model = SECTIONS.get(section)
    if model is None:
        raise NotFoundError("설정 영역")
    merged = {**get_section(s, section), **patch}
    try:
        value = model.model_validate(merged).model_dump()
    except ValidationError as e:
        raise DomainError(
            "SETTINGS_INVALID",
            "설정 값을 확인해 주세요",
            status_code=422,
            details={"errors": [{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()]},
        ) from e
    if section == "budget":
        _check_project_limits(s, value["app_limit"])
    row = s.get(AppSetting, section)
    if row is None:
        s.add(AppSetting(section=section, value=value))
    else:
        row.value = value
    return value


def app_budget(s: Session) -> BudgetSettings:
    return BudgetSettings.model_validate(get_section(s, "budget"))


def _check_project_limits(s: Session, app_limit: float) -> None:
    from ..storage.db import Project

    over = (
        s.query(Project.name)
        .filter(Project.deleted_at.is_(None), Project.budget_limit > app_limit)
        .order_by(Project.name)
        .all()
    )
    if over:
        names = ", ".join(n for (n,) in over[:5])
        raise DomainError(
            "BUDGET_BELOW_PROJECT_LIMITS",
            f"앱 한도를 프로젝트 한도보다 낮출 수 없어요 — 먼저 줄일 프로젝트: {names}",
            status_code=409,
            details={"projects": [n for (n,) in over]},
        )
