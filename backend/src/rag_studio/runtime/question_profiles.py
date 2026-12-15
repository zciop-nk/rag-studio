"""범용 검증 역량 프로필. 공식 출제 비율 또는 성능 보장은 아니다."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

PROFILES: dict[str, dict[str, int]] = {
    "general": {"fact": 30, "procedure": 15, "comparison": 15, "condition": 15, "multi_hop": 15, "reasoning": 10},
    "technical": {
        "fact": 15,
        "procedure": 25,
        "troubleshooting": 20,
        "comparison": 10,
        "condition": 15,
        "exception": 15,
    },
    "structure": {"table": 30, "comparison": 20, "condition": 20, "numerical": 15, "exception": 15},
    "reasoning": {
        "multi_hop": 20,
        "cross_document": 20,
        "condition": 15,
        "numerical": 15,
        "causal": 15,
        "reasoning": 15,
    },
    "temporal": {"temporal": 40, "comparison": 20, "condition": 15, "exception": 15, "conflict": 10},
    "conversation": {"fact": 30, "context": 40, "procedure": 15, "condition": 15},
    "robustness": {"unanswerable": 40, "false_premise": 30, "adversarial": 30},
}


def allocate(count: int, weights: Mapping[str, int]) -> dict[str, int]:
    total = sum(weights.values())
    if total <= 0 or any(v < 0 or v > 100 for v in weights.values()):
        raise ValueError("양수 가중치 필요")
    out = {k: count * v // total for k, v in weights.items()}
    ranked = sorted(weights, key=lambda k: (-(count * weights[k] % total), k))
    for k in ranked[: count - sum(out.values())]:
        out[k] += 1
    return out


def coverage_plan(profile: str, target: int, cases: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Only non-test reviewed DEV and pending DEV/unassigned drafts count toward coverage."""
    if profile not in PROFILES or not 1 <= target <= 100:
        raise ValueError("출제 목표와 프로필을 확인하세요")
    desired = allocate(target, PROFILES[profile])
    reviewed: Counter[str] = Counter()
    drafts: Counter[str] = Counter()
    for case in cases:
        if case.get("source_split") == "test" or case.get("split") in ("test", "train"):
            continue
        kind = case.get("qtype")
        if kind not in desired:
            continue
        if case.get("split") == "dev" and case.get("review_status") == "reviewed":
            reviewed[kind] += 1
        elif case.get("review_status") == "draft":
            drafts[kind] += 1
    missing = {k: max(0, n - reviewed[k] - drafts[k]) for k, n in desired.items()}
    batch_size = min(20, sum(missing.values()))
    batch = allocate(batch_size, missing) if batch_size else {}
    return {
        "profile": profile,
        "target": target,
        "rows": [
            {
                "type": k,
                "target": n,
                "reviewed_dev": reviewed[k],
                "pending_draft": drafts[k],
                "missing": missing[k],
            }
            for k, n in desired.items()
        ],
        "next_batch": {k: v for k, v in batch.items() if v},
        "batch_size": batch_size,
        "scope": "internal development only; no test questions or official scoring",
    }
