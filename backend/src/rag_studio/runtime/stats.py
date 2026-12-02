"""실험 통계(rag_runtime, PLAN PART 09 '통계 비교'·'Pareto·추천').

- 쌍 부트스트랩: 같은 문항에서 두 후보 점수 차이(b - a)를 문항 단위로 다시 뽑아 평균 차이의 95% 구간(백분위)을 만든다.
  seed를 고정하면 결과가 같다(재실행 재현성). 구간이 0을 포함하면 '차이를 확인하지 못함'.
- 쌍 순열 검정: 문항별로 두 후보 점수를 무작위로 바꾸는(부호 뒤집기) 분포에서 양측 p값.
- Pareto: 다른 후보가 모든 목표에서 같거나 낫고 하나 이상에서 나으면 그 후보는 제외. 동점이면 둘 다 남긴다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

DEFAULT_RESAMPLES = 10_000
SMALL_SAMPLE = 30  # 이보다 적은 쌍이면 작은 표본 경고


@dataclass(frozen=True)
class PairedDiff:
    n: int
    mean_a: float
    mean_b: float
    diff: float  # mean(b - a)
    ci_low: float
    ci_high: float
    p_value: float
    resamples: int
    seed: int
    small_sample: bool

    @property
    def significant(self) -> bool:
        return not (self.ci_low <= 0.0 <= self.ci_high)

    def verdict(self) -> str:
        if self.n == 0:
            return "비교할 문항이 없어요"
        if not self.significant:
            return "차이를 확인하지 못했어요(95% 구간이 0을 포함)"
        return "B가 나아요" if self.diff > 0 else "A가 나아요"


def paired_bootstrap(
    a: Sequence[float], b: Sequence[float], *, resamples: int = DEFAULT_RESAMPLES, seed: int = 42, alpha: float = 0.05
) -> PairedDiff:
    """같은 문항 순서의 점수 쌍. 실패 문항은 호출 쪽에서 0점으로 넣는다(제외 문항은 빼고 넣는다)."""
    if len(a) != len(b):
        raise ValueError("두 후보의 문항 수가 달라요 — 같은 문항끼리만 비교할 수 있어요")
    x = np.asarray(a, dtype=float)
    y = np.asarray(b, dtype=float)
    n = len(x)
    if n == 0:
        return PairedDiff(0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, resamples, seed, True)
    d = y - x
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(resamples, n))
    boots = d[idx].mean(axis=1)
    lo, hi = np.quantile(boots, [alpha / 2, 1 - alpha / 2])
    return PairedDiff(
        n=n,
        mean_a=float(x.mean()),
        mean_b=float(y.mean()),
        diff=float(d.mean()),
        ci_low=float(lo),
        ci_high=float(hi),
        p_value=paired_permutation_p(d, resamples=resamples, seed=seed),
        resamples=resamples,
        seed=seed,
        small_sample=n < SMALL_SAMPLE,
    )


def paired_permutation_p(d: np.ndarray, *, resamples: int = DEFAULT_RESAMPLES, seed: int = 42) -> float:
    """부호 뒤집기 순열 검정(양측). 차이가 모두 0이면 1.0."""
    n = len(d)
    if n == 0 or not np.any(d):
        return 1.0
    rng = np.random.default_rng(seed + 1)
    signs = rng.choice(np.array([-1.0, 1.0]), size=(resamples, n))
    null = np.abs((signs * d).mean(axis=1))
    obs = abs(float(d.mean()))
    # +1 보정: p가 0이 되지 않게(관측값도 한 번의 재배치로 센다)
    return float((np.sum(null >= obs - 1e-12) + 1) / (resamples + 1))


def pareto_front(points: dict[str, dict[str, float]], maximize: Sequence[str], minimize: Sequence[str]) -> list[str]:
    """목표 값이 None인 후보는 그 목표를 비교할 수 없어 Pareto 계산에서 뺀다."""
    keys = [k for k, v in points.items() if all(v.get(m) is not None for m in (*maximize, *minimize))]

    def dominates(p: dict[str, float], q: dict[str, float]) -> bool:
        ge = all(p[m] >= q[m] for m in maximize) and all(p[m] <= q[m] for m in minimize)
        gt = any(p[m] > q[m] for m in maximize) or any(p[m] < q[m] for m in minimize)
        return ge and gt

    return [k for k in keys if not any(dominates(points[o], points[k]) for o in keys if o != k)]
