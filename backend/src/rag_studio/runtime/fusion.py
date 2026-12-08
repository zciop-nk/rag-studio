"""후보 결합(rag_runtime). RRF = Σ 1/(k + rank), rank는 1부터. 같은 ID는 한 번만(목록별 최고 순위만 사용).

동점은 (가장 좋은 순위, ID) 순으로 정해 결정적이다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def rrf(
    ranked: Sequence[Sequence[str]], k: int = 60, *, weights: Sequence[float] | None = None
) -> list[tuple[str, float]]:
    if k <= 0:
        raise ValueError("RRF k는 1 이상이어야 해요")
    if weights is None:
        weights = [1.0] * len(ranked)
    if len(weights) != len(ranked) or any(not math.isfinite(w) or w < 0 for w in weights):
        raise ValueError("RRF 가중치를 확인하세요")
    if ranked and not any(weights):
        raise ValueError("RRF 가중치 중 하나 이상이 양수여야 해요")
    score: dict[str, float] = {}
    best: dict[str, int] = {}
    for lst, weight in zip(ranked, weights, strict=True):
        if weight == 0:
            continue
        seen: set[str] = set()
        r = 0
        for doc in lst:
            if doc in seen:  # 한 목록 안 중복은 첫 순위만 쓰고, 순위 자리도 차지하지 않는다
                continue
            seen.add(doc)
            r += 1
            score[doc] = score.get(doc, 0.0) + weight / (k + r)
            best[doc] = min(best.get(doc, r), r)
    return sorted(score.items(), key=lambda x: (-x[1], best[x[0]], x[0]))


def weighted(scored: Sequence[Sequence[tuple[str, float]]], weights: Sequence[float]) -> list[tuple[str, float]]:
    """가중 결합: 목록마다 min-max 정규화(모두 같으면 1.0) 후 가중합. 정규화 방식을 명시해 점수 스케일 혼합을 막는다."""
    if len(scored) != len(weights):
        raise ValueError("목록 수와 가중치 수가 달라요")
    out: dict[str, float] = {}
    for lst, w in zip(scored, weights, strict=True):
        if not lst:
            continue
        vals = [s for _, s in lst]
        lo, hi = min(vals), max(vals)
        for doc, s in lst:
            norm = 1.0 if hi == lo else (s - lo) / (hi - lo)
            out[doc] = out.get(doc, 0.0) + w * norm
    return sorted(out.items(), key=lambda x: (-x[1], x[0]))
