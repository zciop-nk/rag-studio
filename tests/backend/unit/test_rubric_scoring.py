import pytest

from rag_studio.application.rubric_scoring import composite_metrics, fact_coverage, page_coverage
from rag_studio.errors import DomainError


def test_fact_and_page_proxy():
    assert fact_coverage("용지 20 매", ["20매", "양면"]) == 0.5
    assert fact_coverage(None, ["20매"]) is None
    assert fact_coverage("20매", []) is None
    assert page_coverage({("manual.pdf", 1), ("manual.pdf", 2)}, {("manual.pdf", 2)}) == 0.5
    assert page_coverage({("manual.pdf", 1)}, None) is None
    assert page_coverage({("manual.pdf", 1)}, set()) == 0


def test_composite_strict_coverage_and_failed_zero():
    score = {"value": 0.6, "eligible": 2, "failed": 1, "unsupported": 0, "excluded": 0, "n": 2}
    summary = {
        "ended_at": "done",
        "partial": False,
        "executed": 2,
        "total": 2,
        "metrics": {"ndcg": score, "recall": score | {"value": 0.8}},
    }
    weights = {"ndcg": 70.0, "recall": 30.0}
    result = composite_metrics(summary, weights)
    assert result["weighted_proxy"] == pytest.approx(66)
    assert result["components"][0]["failed"] == 1
    assert composite_metrics(summary | {"partial": True}, weights)["weighted_proxy"] is None
    assert composite_metrics(summary | {"metrics": {"ndcg": score}}, weights)["weighted_proxy"] is None
    unsupported = summary | {"metrics": summary["metrics"] | {"recall": score | {"unsupported": 1}}}
    assert composite_metrics(unsupported, weights)["weighted_proxy"] is None
    with pytest.raises(DomainError):
        composite_metrics(summary, {"ndcg": 90.0})
