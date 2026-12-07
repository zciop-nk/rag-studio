"""범용 검증 역량 프로필. 공식 출제 비율 또는 성능 보장은 아니다."""

from __future__ import annotations

from collections.abc import Mapping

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
