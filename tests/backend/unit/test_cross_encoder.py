"""Cross-encoder ranking must not silently lose candidates or rewrite a baseline."""

import pytest

from rag_studio.runtime.cross_encoder import rerank_prefix


def test_prefix_rerank_rank_blend_and_stable_tail():
    ids = ["a", "b", "c", "d", "e"]
    scores = [0.1, 1.2, 1.2]
    assert rerank_prefix(ids, scores, 0.0) == ids
    assert rerank_prefix(ids, scores, 1.0) == ["b", "c", "a", "d", "e"]
    assert rerank_prefix(ids, [], 1.0) == ids
    assert set(rerank_prefix(ids, scores, 0.25)) == set(ids)


@pytest.mark.parametrize(
    "ids,scores,weight",
    [
        (["a", "a"], [1.0], 1.0),
        (["a"], [1.0, 2.0], 1.0),
        (["a"], [float("nan")], 1.0),
        (["a"], [1.0], -0.1),
        (["a"], [1.0], float("nan")),
    ],
)
def test_invalid_cross_encoder_inputs(ids, scores, weight):
    with pytest.raises(ValueError):
        rerank_prefix(ids, scores, weight)
