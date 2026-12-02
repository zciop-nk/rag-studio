"""공식 지표 로컬 어댑터의 실제 native 채점 및 엄격한 입력 분모 검증."""

from __future__ import annotations

import math

import pytest

from rag_studio.application.official_scorer import score
from rag_studio.domain.step09 import OfficialScorerInput
from rag_studio.errors import DomainError


def input_body():
    return {
        "subtrack": "1a",
        "release": "synthetic-fixture",
        "domains": [
            {"name": "a", "qrels": "q1 0 d1 1", "run": "q1 Q0 d1 1 2 fixture"},
            {
                "name": "b",
                "qrels": "q2 0 d1 1",
                "run": "q2 Q0 x 1 2 fixture\nq2 Q0 d1 2 1 fixture",
            },
        ],
    }


def test_actual_native_scorer_macro():
    result = score(OfficialScorerInput.model_validate(input_body()))
    assert result["domains"][0]["ndcg_at_10"] == 1
    assert result["domains"][1]["ndcg_at_10"] == pytest.approx(1 / math.log2(3))
    assert result["macro"] == pytest.approx((1 + 1 / math.log2(3)) / 2)
    assert result["organizer_verified"] is False
    assert result["engine_version"] == "0.5.11"


@pytest.mark.parametrize(
    "run",
    [
        "other Q0 d1 1 2 fixture",
        "q1 Q0 d1 1 2 fixture\nq1 Q0 d1 2 1 fixture",
        "q1 Q0 d1 2 2 fixture",
        "q1 Q0 d1 1 nan fixture",
    ],
)
def test_invalid_topic_or_rank_is_not_scored(run):
    body = input_body()
    body["domains"][0]["run"] = run
    with pytest.raises(DomainError) as err:
        score(OfficialScorerInput.model_validate(body))
    assert err.value.code == "SCORER_INPUT"
