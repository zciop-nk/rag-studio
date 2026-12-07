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


def test_reteco_release_policy_missing_duplicates_unknown_and_ties():
    body = {
        "subtrack": "1a",
        "release": "synthetic-fixture",
        "domains": [
            {
                "name": "a",
                "qrels": "q1 0 a 1\nq2 0 a 1",
                "corpus_ids": "a\nz",
                "run": (
                    "q1 Q0 a 4 1 fixture\n"
                    "q1 Q0 a 1 99 fixture\n"
                    "q1 Q0 z 4 1 fixture\n"
                    "q1 Q0 missing 2 100 fixture\n"
                    "other Q0 a 1 1 fixture\n"
                    "bad line"
                ),
            },
            {"name": "b", "qrels": "q3 0 a 1", "corpus_ids": "a", "run": ""},
        ],
    }
    result = score(OfficialScorerInput.model_validate(body))
    a, b = result["domains"]
    assert result["scoring_policy"] == "reteco_release_input"
    assert a["topics"] == 2 and a["topics_with_results"] == 1
    assert a["ndcg_at_10"] == pytest.approx(1 / (2 * math.log2(3)))
    assert a["warnings"]["duplicate_documents"] == 1
    assert a["warnings"]["unknown_documents"] == 1
    assert a["warnings"]["unknown_topics"] == 1
    assert a["warnings"]["malformed_lines"] == 1
    assert a["warnings"]["duplicate_ranks"] == 1
    assert b["ndcg_at_10"] == 0 and b["topics"] == 1
    assert result["macro"] == pytest.approx(1 / (4 * math.log2(3)))
    assert result["domain_coverage_verified"] is False


def test_reteco_release_rejects_mixed_corpus_availability():
    body = input_body()
    body["domains"][0]["corpus_ids"] = "d1"
    with pytest.raises(DomainError, match="corpus"):
        score(OfficialScorerInput.model_validate(body))
