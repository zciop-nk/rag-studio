from typing import Any

from rag_studio.runtime.diagnostic_planner import route


def row(cid, cause=None, recall=1.0, ndcg=1.0, f1=1.0, verdicts=(), failed=False) -> dict[str, Any]:
    return {
        "id": cid,
        "cause": cause,
        "failed": failed,
        "values": {
            "recall": {"status": "scored", "value": recall},
            "ndcg": {"status": "scored", "value": ndcg},
            "answer_char_f1": {"status": "scored", "value": f1},
        },
        "diagnosis": {"verdicts": [{"verdict": v} for v in verdicts]},
    }


def test_clean_dev_does_not_invent_optimization():
    result = route([row("1")], ["recall", "ndcg"], "retrieve", {"retrieve.bm25"})
    assert result["status"] == "no_signal" and not result["strategies"]


def test_metric_counting_mismatch_blocks_search_change():
    result = route([row("1", recall=0.5, verdicts=("ok", "ok"))], ["recall"], "retrieve", {"retrieve.bm25"})
    assert result["status"] == "review_required"
    assert result["evidence"] == {"metric_definition": ["1"]}


def test_system_error_precedes_quality_optimization():
    result = route([row("1", failed=True), row("2", recall=0.0)], ["recall"], "retrieve", {"retrieve.bm25"})
    assert result["status"] == "review_required" and not result["strategies"]


def test_search_precedes_answer():
    result = route(
        [row("1", recall=0.5, verdicts=("ok", "retrieval_miss")), row("2", f1=0.2)],
        ["recall", "answer_char_f1"],
        "answer",
        {"answer.llm"},
    )
    assert result["strategies"] == ["parameter", "architecture"]
    assert result["evidence"] == {"search": ["1"], "answer": ["2"]}


def test_answer_only_failure_prefers_fixed_retrieval_prompt():
    result = route([row("1", f1=0.2)], ["recall", "answer_char_f1"], "answer", {"answer.llm"})
    assert result["strategies"] == ["prompt", "parameter"]


def test_rank_gap_is_signal_even_when_all_evidence_found():
    result = route([row("1", ndcg=0.5)], ["ndcg"], "retrieve", {"retrieve.bm25"})
    assert result["status"] == "candidate"
    assert result["evidence"] == {"search": ["1"]}


def test_answer_evidence_gap_prioritizes_evidence_count_over_prompt_and_rank():
    item = row("1", ndcg=0.6, f1=0.2)
    item["answer_status"] = "answered"
    item["diagnosis"]["generation_evidence"] = {"status": "generation_input_incomplete"}
    result = route([item], ["recall", "ndcg", "answer_char_f1"], "answer", {"answer.llm"})
    assert result["evidence"] == {"evidence_input": ["1"]}
    assert result["strategies"] == ["parameter"]
    item["answer_status"] = "error"
    assert route([item], ["recall", "ndcg", "answer_char_f1"], "answer", {"answer.llm"})["evidence"] == {
        "search": ["1"]
    }
