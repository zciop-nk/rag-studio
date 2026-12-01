"""검색 지표(rag_runtime, 지표 정의 v1.0 — PLAN PART 09 '평가 지표 정의와 분모 정책').

gold 매핑: 후보 청크의 원문 범위가 gold 범위와 같은 리비전에서 1자 이상 겹치면 그 gold를 찾은 것.
같은 gold를 여러 후보가 찾아도 처음 찾은 후보만 관련(rel=1)으로 센다(중복 계산 금지).

문항 상태(MetricValue)
- scored: 정상 실행 + gold 있음
- failed: 실행 실패(오류·시간 초과) → 0점, 분모에 포함
- excluded: 정의상 제외(답변 불가 문항, gold 없음)
- unsupported: 대상이 후보 위치를 주지 않음(외부 RAG answer-only 등) → N/A
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..domain.schemas import Locator, MetricResult, MetricStatus, MetricValue

METRIC_DEF_VERSION = "1.0"
RETRIEVAL_METRICS = ("recall", "hit", "precision", "mrr", "map", "ndcg")


@dataclass(frozen=True)
class CaseInput:
    case_id: str
    answerable: bool
    gold: Sequence[Locator]
    candidates: Sequence[Locator] | None  # 순위대로. None이면 위치 정보 없음(unsupported)
    failed: bool = False  # 실행 실패(오류·시간 초과)
    failure_reason: str | None = None


def relevance(cands: Sequence[Locator], gold: Sequence[Locator], min_ratio: float = 0.0) -> list[int]:
    """후보별 새로 찾은 gold 번호(없으면 -1). 이미 찾은 gold는 다시 세지 않는다."""
    found: set[int] = set()
    out: list[int] = []
    for c in cands:
        hit = -1
        for gi, g in enumerate(gold):
            if gi not in found and g.matches(c, min_ratio):
                hit = gi
                break
        if hit >= 0:
            found.add(hit)
        out.append(hit)
    return out


def case_scores(cands: Sequence[Locator], gold: Sequence[Locator], k: int) -> dict[str, float]:
    top = list(cands)[:k]
    rel = [1 if g >= 0 else 0 for g in relevance(top, gold)]
    n_gold = len(gold)
    found = sum(rel)
    recall = found / n_gold
    hit = 1.0 if found else 0.0
    precision = found / k
    first = next((i for i, r in enumerate(rel, 1) if r), None)
    mrr = 1.0 / first if first else 0.0
    ap_sum, hits = 0.0, 0
    for i, r in enumerate(rel, 1):
        if r:
            hits += 1
            ap_sum += hits / i
    ap = ap_sum / min(n_gold, k)
    dcg = sum(r / math.log2(i + 1) for i, r in enumerate(rel, 1))
    idcg = sum(1 / math.log2(i + 1) for i in range(1, min(n_gold, k) + 1))
    return {"recall": recall, "hit": hit, "precision": precision, "mrr": mrr, "map": ap, "ndcg": dcg / idcg}


def case_values(case: CaseInput, k: int) -> dict[str, MetricValue]:
    """문항 하나의 지표별 MetricValue."""
    if not case.answerable:
        return {m: MetricValue(status=MetricStatus.EXCLUDED, reason="답변 불가 문항") for m in RETRIEVAL_METRICS}
    if not case.gold:
        return {m: MetricValue(status=MetricStatus.EXCLUDED, reason="gold 없음") for m in RETRIEVAL_METRICS}
    if case.failed:
        return {m: MetricValue.failed(case.failure_reason or "실행 실패") for m in RETRIEVAL_METRICS}
    if case.candidates is None:
        return {
            m: MetricValue(status=MetricStatus.UNSUPPORTED, reason="후보 위치 정보 없음") for m in RETRIEVAL_METRICS
        }
    return {
        m: MetricValue(status=MetricStatus.SCORED, value=v)
        for m, v in case_scores(case.candidates, case.gold, k).items()
    }


def aggregate(cases: Sequence[CaseInput], k: int) -> tuple[dict[str, MetricResult], dict[str, dict[str, MetricValue]]]:
    per_case = {c.case_id: case_values(c, k) for c in cases}
    results = {m: MetricResult.aggregate(m, [per_case[c.case_id][m] for c in cases], k=k) for m in RETRIEVAL_METRICS}
    return results, per_case


def abstention_accuracy(rows: Sequence[tuple[bool, str | None, bool]]) -> MetricResult:
    """보류 정확도: (answerable, answer_status, failed). 답변 불가 → 보류해야 정답, 답변 가능 → 답해야 정답.
    시간 초과·오류(failed)는 보류로 세지 않고 0점(failed)."""
    vals = []
    for answerable, status, failed in rows:
        if failed or status in (None, "error"):
            vals.append(MetricValue.failed("실행·생성 오류"))
            continue
        ok = (status == "abstained") if not answerable else (status == "answered")
        vals.append(MetricValue(status=MetricStatus.SCORED, value=1.0 if ok else 0.0))
    return MetricResult.aggregate("abstention_accuracy", vals)


def citation_validity(rows: Sequence[tuple[bool, bool]]) -> MetricResult:
    """인용 유효성: (답했나, 모든 인용이 생성 입력 후보 안에 있나). 답하지 않은 문항은 제외."""
    vals = [
        MetricValue(status=MetricStatus.SCORED, value=1.0 if valid else 0.0)
        if answered
        else MetricValue(status=MetricStatus.EXCLUDED, reason="답 없음")
        for answered, valid in rows
    ]
    return MetricResult.aggregate("citation_validity", vals)


def percentile(values: Sequence[float], q: float) -> float | None:
    """선형 보간 분위수. 값이 없으면 None(미측정)."""
    if not values:
        return None
    xs = sorted(values)
    pos = (len(xs) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)
