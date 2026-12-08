"""사용자 제공 key_facts와 페이지 근거의 로컬 비교. 주최 측 채점기의 대체물이 아니다."""

from __future__ import annotations

import math
from statistics import mean
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..errors import DomainError
from ..runtime.answer_metrics import normalize
from ..storage.models_data import Document, EvalCaseRow, RunRow
from . import datasets, evaluations


class RubricInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    answer_weight: float = Field(ge=0, le=100)
    evidence_weight: float = Field(ge=0, le=100)


def fact_coverage(answer: str | None, facts: list[str]) -> float | None:
    expected = list(dict.fromkeys(normalize(fact) for fact in facts if normalize(fact)))
    if answer is None or not expected:
        return None
    text = normalize(answer)
    return sum(fact in text for fact in expected) / len(expected)


def page_coverage(expected: set[tuple[str, int]], candidates: set[tuple[str, int]] | None) -> float | None:
    if not expected or candidates is None:
        return None
    return len(expected & candidates) / len(expected)


def score(s: Session, pid: str, eid: str, body: RubricInput) -> dict[str, Any]:
    ev = evaluations.get_evaluation(s, pid, eid)
    d = datasets.get_dataset(s, pid, ev.dataset_id)
    manifest = d.import_manifest or {}
    if d.split_policy != "official" or manifest.get("status") != "accepted":
        raise DomainError("RUBRIC_SOURCE_REQUIRED", "공식 문항 원본에 등록된 채점 자료가 필요해요", status_code=422)
    if abs(body.answer_weight + body.evidence_weight - 100) > 0.000001:
        raise DomainError("RUBRIC_WEIGHTS", "가중치 합계는 100이어야 해요", status_code=422)
    raw_rows = manifest.get("rows", [])
    source = {str(r.get("external_id") or f"row-{i}"): r for i, r in enumerate(raw_rows, 1)}
    rows = {r.case_id: r for r in evaluations.results_of(s, eid)}
    items: list[dict[str, Any]] = []
    for cid in ev.case_ids:
        case = s.get(EvalCaseRow, cid)
        if case is None or case.dataset_id != d.id:
            raise DomainError("RUBRIC_CASE_MISSING", "원본 문항 연결을 확인하세요", status_code=409)
        original = source.get(case.external_id or "", {})
        facts = original.get("key_facts") or []
        expected = {(p["doc"], p["page"]) for p in original.get("gold_pages", [])}
        result = rows.get(cid)
        answer = None
        candidate_pages = None
        if result is not None:
            run = s.get(RunRow, result.run_id) if result.run_id else None
            answer = (run.payload or {}).get("run", {}).get("answer") if run else None
            if result.failed or result.answer_status == "error":
                answer_score = 0.0 if facts or not case.answerable else None
            elif not original.get("answerable", case.answerable):
                answer_score = result.values.get("abstention_accuracy", {}).get("value")
            elif result.answer_status == "abstained" and facts:
                answer_score = 0.0
            else:
                answer_score = fact_coverage(answer, facts)
            # 후보 위치가 제공되지 않았다면 N/A. 검색 후보 페이지와 실제 답변 인용은 구분한다.
            if result.candidates:
                candidate_pages = set()
                for cand in result.candidates[: ev.k]:
                    loc = cand.get("locator") or {}
                    doc = s.get(Document, loc.get("document_id")) if loc.get("document_id") else None
                    if doc and doc.project_id == pid and isinstance(loc.get("page"), int):
                        candidate_pages.add((doc.name, loc["page"]))
                if not candidate_pages:
                    candidate_pages = None
            elif not ev.preflight.get("conditions", {}).get("external") or (
                run is not None and (run.payload or {}).get("candidate_locators_provided") is True
            ):
                candidate_pages = set()
            evidence_score = 0.0 if result.failed and expected else page_coverage(expected, candidate_pages)
        else:
            answer_score = evidence_score = None
        items.append(
            {
                "case_id": cid,
                "external_id": case.external_id,
                "answer_eligible": bool(facts) or not original.get("answerable", case.answerable),
                "evidence_eligible": bool(expected),
                "answer": answer_score,
                "evidence": evidence_score,
                "executed": result is not None,
            }
        )

    def component(name: str) -> dict[str, Any]:
        eligible = [r for r in items if r[f"{name}_eligible"]]
        vals = [r[name] for r in eligible if r[name] is not None]
        return {"eligible": len(eligible), "scored": len(vals), "value": mean(vals) if vals else None}

    answer_summary = component("answer")
    evidence_summary = component("evidence")
    weighted = 0.0
    complete = len(rows) == len(ev.case_ids) and bool(ev.case_ids)
    for weight, part in ((body.answer_weight, answer_summary), (body.evidence_weight, evidence_summary)):
        if weight:
            if not part["eligible"] or part["scored"] != part["eligible"] or part["value"] is None:
                complete = False
            else:
                weighted += weight * part["value"]
    return {
        "scope": "user_rubric_proxy",
        "organizer_verified": False,
        "official_score": None,
        "weighted_proxy": weighted if complete else None,
        "answer": answer_summary,
        "evidence": evidence_summary,
        "weights": body.model_dump(),
        "case_count": len(items),
        "cases": items,
        "notes": [
            "핵심 사실 문자열 포함률은 의미·부정·수치 정답 판정이 아니에요.",
            "검색 후보의 문서명·페이지 일치는 생성 답변의 인용 정확성이 아니에요.",
            "실제 주최 측 채점 규칙·숨겨진 정답·토큰 조정은 별도 확인해야 해요.",
        ],
    }


class CompositeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    weights: dict[str, float] = Field(min_length=1, max_length=16)


def composite_metrics(summary: dict[str, Any], weights: dict[str, float]) -> dict[str, Any]:
    """User weights over already measured normalized metrics. Never renormalize missing data."""
    catalog = {m["id"] for m in evaluations.METRIC_CATALOG}
    if (
        not weights
        or not set(weights) <= catalog
        or any(not math.isfinite(w) or w <= 0 or w > 100 for w in weights.values())
        or not math.isclose(sum(weights.values()), 100, abs_tol=1e-6)
    ):
        raise DomainError("COMPOSITE_WEIGHTS", "등록된 지표의 양수 가중치 합계가 100이어야 해요", status_code=422)
    complete = (
        bool(summary.get("ended_at")) and not summary.get("partial") and summary["executed"] == summary["total"] > 0
    )
    value = 0.0
    components = []
    for metric, weight in sorted(weights.items()):
        part = summary["metrics"].get(metric) or {}
        score = part.get("value")
        usable = (
            isinstance(score, (float, int))
            and math.isfinite(score)
            and 0 <= score <= 1
            and part.get("eligible", 0) > 0
            and part.get("unsupported", 0) == 0
            and part.get("n") == summary["total"]
        )
        contribution = weight * float(score) if usable and isinstance(score, (float, int)) else None
        if contribution is None:
            complete = False
        else:
            value += contribution
        components.append(
            {
                "metric": metric,
                "weight": weight,
                "value": score if usable else None,
                "eligible": part.get("eligible", 0),
                "failed": part.get("failed", 0),
                "excluded": part.get("excluded", 0),
                "unsupported": part.get("unsupported", 0),
                "is_estimate": bool(part.get("is_estimate")),
                "contribution": contribution,
            }
        )
    return {
        "scope": "user_composite_proxy",
        "official_score": None,
        "weighted_proxy": value if complete else None,
        "complete": complete,
        "components": components,
        "is_estimate": any(p["is_estimate"] for p in components),
        "notes": [
            "사용자가 선택한 지표별 평균의 가중합이며 공식 채점이 아니에요.",
            "정의상 제외와 실행 실패(0점)를 구분하고 미지원·미측정 지표의 가중치를 재분배하지 않아요.",
            "지표마다 평가 가능한 문항 분모가 다를 수 있어요.",
        ],
    }


def composite(s: Session, pid: str, eid: str, body: CompositeInput) -> dict[str, Any]:
    ev = evaluations.get_evaluation(s, pid, eid)
    return composite_metrics(evaluations.summary(s, ev), body.weights)
