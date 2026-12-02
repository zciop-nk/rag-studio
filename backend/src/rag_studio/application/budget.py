"""유료 호출 게이트(절대 규칙 6): 외부 전송 정책 → 한도 0원 → 단가 미상 → 예상 비용 > 남은 한도 → 확인 요청.

네트워크 호출 전에 모두 검사한다. 하나라도 걸리면 호출 0회.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..domain.providers import Price, PricingSettings, Provider, ProvidersSettings
from ..errors import DomainError
from ..storage.db import Project, UsageRecord
from .settings_service import app_budget, get_section


def provider(s: Session, provider_id: str) -> Provider:
    items = ProvidersSettings.model_validate(get_section(s, "providers")).items
    p = next((x for x in items if x.id == provider_id), None)
    if p is None:
        raise DomainError(
            "PROVIDER_UNKNOWN",
            f"제공자 '{provider_id}'가 없어요 — 앱 설정 > AI 모델·API에서 추가하세요",
            status_code=422,
        )
    if not p.enabled:
        raise DomainError("PROVIDER_DISABLED", f"제공자 '{provider_id}'가 꺼져 있어요", status_code=422)
    return p


def price_of(s: Session, p: Provider, model: str) -> Price | None:
    items = PricingSettings.model_validate(get_section(s, "pricing")).items
    return next((x for x in items if x.provider_kind == p.kind and x.model == model), None)


def estimate_tokens(text: str) -> int:
    """대략적 토큰 수(한국어 혼합 기준 글자 1.5자당 1토큰). 화면에는 '추정'으로 표시한다."""
    return max(1, int(len(text) / 1.5))


def month_spend(s: Session, project_id: str | None = None) -> float:
    now = datetime.now(UTC)
    start = datetime(now.year, now.month, 1, tzinfo=UTC)
    q = select(func.coalesce(func.sum(UsageRecord.cost_est), 0.0)).where(UsageRecord.created_at >= start)
    if project_id:
        q = q.where(UsageRecord.project_id == project_id)
    return float(s.scalar(q) or 0.0)


def remaining_budget(s: Session, project_id: str) -> float:
    """예약 전 현재 기록을 기준으로 계산한 잔액. 동시 호출 예약은 별도 보강 대상이다."""
    proj = s.get(Project, project_id)
    proj_limit = proj.budget_limit if proj else 0.0
    return min(proj_limit - month_spend(s, project_id), app_budget(s).app_limit - month_spend(s))


def gate(
    s: Session, project_id: str, p: Provider, model: str, prompt_text: str, max_tokens: int, confirmed: bool
) -> dict[str, Any]:
    """유료 호출 허용 여부. 허용되면 예상 정보를, 아니면 DomainError(호출 없음)."""
    if not p.paid:
        # 무료라는 사실이 외부 전송을 허용한다는 의미는 아니다.
        url = urlsplit(p.base_url)
        if url.hostname not in ("127.0.0.1", "::1") or url.username or url.password:
            raise DomainError(
                "LOCAL_PROVIDER_REQUIRED",
                "Ollama는 로컬 루프백 주소(127.0.0.1 또는 ::1)만 사용할 수 있어요",
                status_code=403,
                stage="generate",
            )
        return {"paid": False, "estimate": 0.0}
    sec = get_section(s, "security")
    if sec.get("external_transfer", "block") == "block":
        raise DomainError(
            "EXTERNAL_BLOCKED",
            "외부 전송이 차단돼 있어요 — 앱 설정 > 보안에서 '실행할 때마다 묻기'로 바꿔야 외부 API를 쓸 수 있어요",
            status_code=403,
            stage="generate",
        )
    proj = s.get(Project, project_id)
    proj_limit = proj.budget_limit if proj else 0.0
    app_limit = app_budget(s).app_limit
    if proj_limit <= 0 or app_limit <= 0:
        raise DomainError(
            "BUDGET_ZERO",
            f"비용 한도가 0원이라 유료 API를 부르지 않았어요(프로젝트 {proj_limit:,.0f}원 · 앱 {app_limit:,.0f}원)"
            " — 로컬 모델(Ollama)이나 추출형 답변을 쓰세요",
            status_code=402,
            stage="generate",
            details={"project_limit": proj_limit, "app_limit": app_limit},
        )
    price = price_of(s, p, model)
    if price is None:
        raise DomainError(
            "PRICE_UNKNOWN",
            f"{p.kind}/{model} 단가를 몰라 비용을 추정할 수 없어 부르지 않았어요"
            " — 비용·사용량 설정에서 단가를 입력하세요",
            status_code=402,
            stage="generate",
        )
    tin, tout = estimate_tokens(prompt_text), max_tokens
    est = tin / 1000 * price.input_per_1k + tout / 1000 * price.output_per_1k
    remaining = remaining_budget(s, project_id)
    info = {
        "paid": True,
        "estimate": round(est, 2),
        "remaining": round(remaining, 2),
        "tokens_in_est": tin,
        "tokens_out_max": tout,
        "price_updated_at": price.updated_at,
    }
    if est > remaining:
        raise DomainError(
            "BUDGET_EXCEEDED",
            f"이 호출은 약 {est:,.0f}원(추정)이 드는데 남은 한도는 {remaining:,.0f}원이에요",
            status_code=402,
            stage="generate",
            details=info,
        )
    if confirmed is not True:
        raise DomainError(
            "COST_CONFIRM_REQUIRED",
            f"이 호출은 약 {est:,.0f}원(추정)이 들어요. 남은 한도 {remaining:,.0f}원 — 확인 후 다시 실행하세요",
            status_code=409,
            stage="generate",
            details=info,
        )
    return info


def record(
    s: Session, project_id: str, p: Provider, model: str, tokens_in: int | None, tokens_out: int | None
) -> float | None:
    if not p.paid:
        return None
    price = price_of(s, p, model)
    cost = None
    if price and tokens_in is not None and tokens_out is not None:
        cost = tokens_in / 1000 * price.input_per_1k + tokens_out / 1000 * price.output_per_1k
    s.add(
        UsageRecord(
            project_id=project_id,
            provider=p.kind,
            model=model,
            tokens_in=tokens_in or 0,
            tokens_out=tokens_out or 0,
            cost_est=cost,
        )
    )
    return cost
