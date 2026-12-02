"""STEP 07 통계: 알려진 분포 fixture로 부트스트랩 95% 구간 포함률(명목 95% ± 2%) · seed 재현성 · 순열 검정 · Pareto."""

from __future__ import annotations

import numpy as np
import pytest

from rag_studio.runtime import stats as S


def test_bootstrap_ci_coverage_is_nominal():
    """참 평균 차이가 0.1인 정규 분포 쌍(n=100)을 1000번 만들어 95% 구간이 참값을 포함하는 비율을 센다(표준오차 약 0.7%)."""
    rng = np.random.default_rng(2026)
    reps, n, true_diff = 1000, 100, 0.1
    hits = 0
    for r in range(reps):
        a = rng.normal(0.5, 0.2, n)
        b = a + true_diff + rng.normal(0.0, 0.15, n)
        res = S.paired_bootstrap(a.tolist(), b.tolist(), resamples=2000, seed=r)
        hits += res.ci_low <= true_diff <= res.ci_high
    coverage = hits / reps
    assert 0.93 <= coverage <= 0.97, coverage  # 명목 95% ± 2%


def test_seed_fixed_is_reproducible_and_seed_matters():
    a = [1, 0, 1, 1, 0, 1, 0, 0, 1, 1] * 4
    b = [1, 1, 1, 1, 0, 1, 1, 0, 1, 1] * 4
    r1 = S.paired_bootstrap(a, b, resamples=3000, seed=7)
    r2 = S.paired_bootstrap(a, b, resamples=3000, seed=7)
    assert r1 == r2  # 재실행 재현성
    cont_a = [0.1 * i % 1 for i in range(37)]
    cont_b = [(x + 0.05 + 0.03 * (i % 5)) for i, x in enumerate(cont_a)]
    c7 = S.paired_bootstrap(cont_a, cont_b, resamples=3000, seed=7)
    c8 = S.paired_bootstrap(cont_a, cont_b, resamples=3000, seed=8)
    assert c7 == S.paired_bootstrap(cont_a, cont_b, resamples=3000, seed=7)
    assert (c7.ci_low, c7.ci_high) != (c8.ci_low, c8.ci_high)  # seed가 결과에 반영된다
    assert r1.diff == pytest.approx(0.2) and r1.significant and r1.verdict() == "B가 나아요"
    assert r1.p_value < 0.05 and r1.small_sample is False


def test_no_difference_and_small_sample():
    a = [0.5, 0.7, 0.2, 0.9, 0.4]
    r = S.paired_bootstrap(a, a, resamples=500)
    assert r.diff == 0.0 and r.p_value == 1.0 and not r.significant
    assert r.small_sample is True and "차이를 확인하지 못했어요" in r.verdict()
    noisy = S.paired_bootstrap([0, 1, 0, 1, 1, 0], [1, 0, 0, 1, 1, 1], resamples=2000)
    assert not noisy.significant  # 6문항의 작은 차이는 확인하지 못함
    with pytest.raises(ValueError):
        S.paired_bootstrap([1, 0], [1])
    assert S.paired_bootstrap([], []).verdict() == "비교할 문항이 없어요"


def test_pareto_front():
    pts = {
        "A": {"ndcg": 0.70, "p50": 120},
        "B": {"ndcg": 0.75, "p50": 300},
        "C": {"ndcg": 0.68, "p50": 400},  # A가 모든 면에서 나음 → 제외
        "D": {"ndcg": 0.75, "p50": 300},  # B와 동점 → 둘 다 남김
        "E": {"ndcg": None, "p50": 50},  # 측정 안 됨 → 계산에서 뺌
    }
    assert S.pareto_front(pts, maximize=["ndcg"], minimize=["p50"]) == ["A", "B", "D"]  # type: ignore[arg-type]
