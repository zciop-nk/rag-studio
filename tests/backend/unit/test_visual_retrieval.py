import pytest

from rag_studio.adapters.parsers import ParseError
from rag_studio.adapters.visual_retrieval import rank


def test_similarity_order_and_tie():
    assert rank([0.2, 0.9, 0.9, -0.2], 3) == [1, 2, 0]


@pytest.mark.parametrize("scores", [[float("nan")], [2.0], [], [True]])
def test_invalid_similarity_rejected(scores):
    with pytest.raises(ParseError):
        rank(scores, 1)
