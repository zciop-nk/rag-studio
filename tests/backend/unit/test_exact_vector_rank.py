"""Exact vector rank optimization: ties, filters, score identity and invalid values."""

import numpy as np
import pytest

from rag_studio.runtime.dense import exact_top_k


@pytest.mark.parametrize("k", [0, 1, 10, 100, 1001])
@pytest.mark.parametrize("filtered", [False, True])
def test_exact_top_k_matches_previous_sort(k, filtered):
    rng = np.random.default_rng(42)
    sims = rng.integers(-10, 11, size=1000).astype(np.float32) / 10
    ids = [f"d{i}" for i in range(len(sims))]
    allowed = set(ids[::3]) if filtered else None
    order = sorted(range(len(ids)), key=lambda i: (-float(sims[i]), i))
    expected = [(ids[i], float(sims[i])) for i in order if allowed is None or ids[i] in allowed][:k]
    assert exact_top_k(ids, sims, k, allowed) == expected


def test_exact_top_k_empty_and_invalid():
    assert exact_top_k([], np.array([], dtype=np.float32), 10) == []
    assert exact_top_k(["a"], np.array([1.0]), 10, set()) == []
    with pytest.raises(ValueError):
        exact_top_k(["a"], np.array([float("nan")]), 10)
    with pytest.raises(ValueError):
        exact_top_k(["a"], np.array([1.0, 2.0]), 10)
