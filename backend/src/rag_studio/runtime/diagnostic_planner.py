"""Read-only diagnostic routing. Observed evidence is a hypothesis, not an approval."""

from __future__ import annotations

from typing import Any

RULE_VERSION = "1.1"
SEARCH = ("recall", "hit", "mrr", "ndcg", "map")
ANSWER = ("answer_exact_match", "answer_char_f1", "abstention_accuracy", "citation_validity", "faithfulness_judge")
MANUAL = {"system_error", "no_data", "filter_drop"}


def route(rows: list[dict[str, Any]], metrics: list[str], mode: str, node_types: set[str]) -> dict[str, Any]:
    """Return a bounded list of hypotheses; never run a model or change a configuration."""
    evidence: dict[str, list[str]] = {}
    for row in rows:
        cid = row["id"]
        cause = row.get("confirmed_cause") or row.get("cause")
        values = row.get("values", {})
        verdicts = row.get("diagnosis", {}).get("verdicts", [])
        recall = values.get("recall", {})
        if row.get("failed") or cause in MANUAL:
            evidence.setdefault("manual", []).append(cid)
        elif (
            recall.get("status") == "scored"
            and recall.get("value") is not None
            and recall["value"] < 1
            and verdicts
            and all(v.get("verdict") == "ok" for v in verdicts)
        ):
            evidence.setdefault("metric_definition", []).append(cid)
        else:
            search_gap = cause in {"retrieval_miss", "rank_low", "rerank_drop"} or any(
                values.get(m, {}).get("status") == "scored" and values[m].get("value", 1) < 1
                for m in SEARCH
                if m in metrics and values.get(m, {}).get("value") is not None
            )
            answer_gap = mode == "answer" and (
                cause in {"abstain_wrong", "generation_error"}
                or any(
                    values.get(m, {}).get("status") == "scored" and values[m]["value"] < 1
                    for m in ANSWER
                    if m in metrics and values.get(m, {}).get("value") is not None
                )
            )
            coverage = row.get("diagnosis", {}).get("generation_evidence") or {}
            if (
                answer_gap
                and row.get("answer_status") != "error"
                and coverage.get("status") == "generation_input_incomplete"
                and cause not in {"retrieval_miss", "rank_low", "rerank_drop"}
            ):
                evidence.setdefault("evidence_input", []).append(cid)
            elif search_gap:
                evidence.setdefault("search", []).append(cid)
            elif answer_gap:
                evidence.setdefault("answer", []).append(cid)
    if evidence.get("manual") or evidence.get("metric_definition"):
        return {
            "status": "review_required",
            "rule_version": RULE_VERSION,
            "reason": "실행·자료·필터 또는 지표 정의를 먼저 확인하세요. 구성 변경으로 가리지 않아요.",
            "evidence": evidence,
            "strategies": [],
        }
    if evidence.get("search"):
        strategies = ["parameter", "architecture"]
        reason = "검색 근거 또는 순위 저하부터 개선 가설을 비교해요."
    elif evidence.get("evidence_input"):
        strategies = ["parameter"]
        reason = "검색에는 있었지만 생성 입력에서 빠진 근거를 먼저 확인하고 근거 수를 비교해요."
    elif evidence.get("answer"):
        strategies = ["prompt", "parameter"] if "answer.llm" in node_types else ["parameter"]
        reason = "검색과 모델을 고정하고 답변 개선 가설부터 비교해요."
    else:
        return {
            "status": "no_signal",
            "rule_version": RULE_VERSION,
            "reason": "측정된 지표에서 변경할 근거를 찾지 못했어요. DEV 유형과 정답·채점 기준을 보강하세요.",
            "evidence": evidence,
            "strategies": [],
        }
    return {
        "status": "candidate",
        "rule_version": RULE_VERSION,
        "reason": reason,
        "evidence": evidence,
        "strategies": strategies,
    }
