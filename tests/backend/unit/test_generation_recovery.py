import pytest

from rag_studio.runtime.generation_recovery import replay


def row(status: str = "answered", error: str | None = None, answer: str | None = "Paris"):
    return {
        "id": "q",
        "cohort": "dev",
        "ranked": ["a"],
        "evidence": ["a"],
        "status": status,
        "error": error,
        "answer": answer,
        "ms": 10,
        "tokens": [20, 3],
    }


def test_preserves_success_and_abstention():
    for a in (row(), row("abstained", answer=None), row("error", "CITATION_FORGED", None)):
        result = replay(a, row(answer="Lyon"))
        assert result["answer"] == a["answer"] and not result["retry_attempted"]


def test_missing_citation_only_retries_and_counts_cost():
    a = row("error", "CITATION_MISSING", None)
    result = replay(a, row())
    assert result["retry_attempted"] and result["retry_accepted"]
    assert result["answer"] == "Paris" and result["ms"] == 20 and result["tokens"] == [40, 6]
    result = replay(a, row("abstained", answer=None))
    assert result["retry_attempted"] and not result["retry_accepted"]
    assert result["error"] == "CITATION_MISSING"


def test_rejects_changed_evidence():
    with pytest.raises(ValueError, match="evidence"):
        replay(row(), {**row(), "evidence": ["b"]})
