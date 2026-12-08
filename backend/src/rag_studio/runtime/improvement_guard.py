"""Fail-closed paired quality gate for diagnosis-driven improvement."""

from __future__ import annotations

import math


def compare(
    baseline: dict[str, dict],
    candidate: dict[str, dict],
    case_ids: list[str],
    metrics: list[str],
) -> dict:
    expected = set(case_ids)
    reasons = []
    details = {}
    if not expected or len(expected) != len(case_ids) or baseline.keys() != expected or candidate.keys() != expected:
        return {"passed": False, "reasons": ["동일 전체 문항 필요"], "metrics": {}}
    if not metrics or len(set(metrics)) != len(metrics):
        return {"passed": False, "reasons": ["유효한 지표 목록 필요"], "metrics": {}}
    for metric in metrics:
        worse, improved, invalid = [], [], []
        scored = 0
        for cid in case_ids:
            a, b = baseline[cid].get(metric), candidate[cid].get(metric)
            if not isinstance(a, dict) or not isinstance(b, dict):
                invalid.append(cid)
                continue
            x, y = a.get("status"), b.get("status")
            if x == y and x in ("excluded", "unsupported") and a.get("value") is None and b.get("value") is None:
                continue
            if x not in ("scored", "failed") or y != "scored":
                invalid.append(cid)
                continue
            av, bv = a.get("value"), b.get("value")
            if not all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1 for v in (av, bv)):
                invalid.append(cid)
                continue
            if x == "failed" and av != 0:
                invalid.append(cid)
                continue
            scored += 1
            if bv < av - 1e-12:
                worse.append(cid)
            elif bv > av + 1e-12:
                improved.append(cid)
        if worse or invalid:
            reasons.append(f"{metric}: 하락 {len(worse)}문항, 비교 불가/실패 {len(invalid)}문항")
        details[metric] = {"scored": scored, "worsened_ids": worse, "improved_ids": improved, "invalid_ids": invalid}
    if not any(row["scored"] for row in details.values()):
        reasons.append("채점 가능한 지표가 없어요")
    return {"passed": not reasons, "reasons": reasons, "metrics": details}
