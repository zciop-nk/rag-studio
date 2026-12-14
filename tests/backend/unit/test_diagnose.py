"""P14 완료 기준: 실패 분류 7종이 추적 데이터로 구분된다. gold 3개 중 1개만 검색 · 시스템 오류는 근거 부족이 아님."""

from __future__ import annotations

from rag_studio.domain.schemas import Locator
from rag_studio.runtime import diagnose as D


def L(s: int, e: int) -> Locator:
    return Locator(document_id="d", revision_id="r", page=None, char_start=s, char_end=e)


G1, G2, G3 = L(0, 50), L(100, 150), L(200, 250)
X = [L(1000 + i * 10, 1005 + i * 10) for i in range(10)]  # 무관 후보


def S(name: str, *cands: Locator) -> D.StageView:
    return D.StageView(name, list(cands))


def trace(stages, gold=(G1,), k=3, **kw) -> D.CaseTrace:
    return D.CaseTrace(answerable=True, gold=list(gold), stages=stages, k=k, **kw)


def test_seven_causes_are_distinguished():
    base_ok = [S("b:retrieve.bm25", G1, X[0]), S("f:fuse.rrf", G1, X[0])]
    cases = {
        "retrieval_miss": trace([S("b:retrieve.bm25", X[0], X[1]), S("f:fuse.rrf", X[0], X[1])]),
        "rank_low": trace([S("b:retrieve.bm25", X[0], X[1], X[2], G1), S("f:fuse.rrf", X[0], X[1], X[2], G1)]),
        "filter_drop": trace([S("b:retrieve.bm25", G1, X[0]), S("m:filter.meta", X[0])]),
        "rerank_drop": trace([S("b:retrieve.bm25", G1, X[0], X[1]), S("r:rerank.lexical", X[0])]),
        "abstain_wrong": trace(base_ok, answer_status="abstained", evidence=[G1]),
        "generation_error": trace(base_ok, answer_status="error", answer_error_code="CITATION_FORGED"),
        "system_error": trace([], system_error="timeout", answer_status="abstained"),
    }
    got = {name: D.classify(t)["cause"] for name, t in cases.items()}
    assert got == {name: name for name in cases}
    assert set(got.values()) == set(D.CAUSES)  # 7종 모두
    ok = D.classify(trace(base_ok, answer_status="answered", citations=[L(10, 20)]))
    assert ok["cause"] is None


def test_one_of_three_gold_found():
    st = [S("b:retrieve.bm25", G1, X[0], X[1]), S("f:fuse.rrf", G1, X[0], X[1])]
    r = D.classify(trace(st, gold=(G1, G2, G3)))
    assert r["cause"] == "retrieval_miss"
    assert [v["verdict"] for v in r["verdicts"]] == ["ok", "retrieval_miss", "retrieval_miss"]
    assert r["verdicts"][0]["final_rank"] == 1
    assert "3개 중 2개" in r["hypotheses"][0]["evidence"]


def test_most_upstream_cause_wins_and_others_are_hypotheses():
    st = [S("b:retrieve.bm25", G1, X[0], G2), S("m:filter.meta", X[0], G2), S("f:fuse.rrf", X[0], X[1], X[2], G2)]
    r = D.classify(trace(st, gold=(G1, G2, G3)))
    assert r["cause"] == "retrieval_miss"  # G3 검색 누락이 가장 위쪽
    assert [h["cause"] for h in r["hypotheses"]] == ["retrieval_miss", "filter_drop", "rank_low"]
    assert r["hypotheses"][1]["strength"] == "medium"


def test_system_error_never_counts_as_abstain():
    r = D.classify(trace([], system_error="INDEX_REQUIRED", answer_status="abstained", evidence=[G1]))
    assert r["cause"] == "system_error" and r["hypotheses"][0]["label"] == "시스템 오류"


def test_unanswerable_and_citation_cases():
    st = [S("b:retrieve.bm25", X[0])]
    un = D.CaseTrace(answerable=False, gold=[], stages=st, answer_status="answered")
    assert D.classify(un)["cause"] == "generation_error"
    un_ok = D.CaseTrace(answerable=False, gold=[], stages=st, answer_status="abstained")
    assert D.classify(un_ok)["cause"] is None
    good = [S("b:retrieve.bm25", G1)]
    wrong_cite = trace(good, answer_status="answered", citations=[X[0]])
    assert D.classify(wrong_cite)["cause"] == "generation_error"
    no_data = trace(good, gold_in_snapshot=False)
    assert D.classify(no_data)["cause"] == "no_data"
    assert D.classify(trace(good))["cause"] is None  # 검색만 평가 + 성공


def test_recovered_gold_is_not_a_failure():
    stages = [
        S("b:retrieve.bm25", G1),
        S("r:rerank.lexical", X[0]),
        S("d:retrieve.dense", G1),
        S("f:fuse.rrf", G1, X[0]),
    ]
    result = D.classify(trace(stages))
    assert result["cause"] is None
    assert result["verdicts"][0]["final_rank"] == 1


def test_recovered_gold_is_classified_at_final_rank_or_last_loss():
    stages = [
        S("b:retrieve.bm25", G1),
        S("r:rerank.lexical", X[0]),
        S("d:retrieve.dense", G1),
    ]
    assert D.classify(trace([*stages, S("f:fuse.rrf", X[0], X[1], G1)], k=2))["cause"] == "rank_low"
    result = D.classify(trace([*stages, S("m:filter.meta", X[0])]))
    assert result["cause"] == "filter_drop"
    assert result["verdicts"][0]["lost_at"] == "m:filter.meta"


def test_context_expansion_can_find_gold_not_seen_by_retrievers():
    stages = [S("b:retrieve.bm25", X[0]), S("x:context.expand", X[0], G1)]
    assert D.classify(trace(stages))["cause"] is None


def test_dag_excludes_unrelated_branch_from_failure_cause():
    stages = [
        S("b:retrieve.bm25", G1),
        S("d:retrieve.dense", X[0]),
        S("m:filter.meta", X[0]),
        S("d:selected_candidates", X[0]),
    ]
    result = D.classify(trace(stages, edges=[("b", "m")]))
    assert result["cause"] == "retrieval_miss"
    assert result["verdicts"][0]["lost_at"] is None


def test_dag_identifies_connected_loss_not_adjacent_stage():
    stages = [
        S("b:retrieve.bm25", G1),
        S("d:retrieve.dense", X[0]),
        S("m:filter.meta", X[0]),
        S("f:fuse.rrf", X[0]),
    ]
    result = D.classify(trace(stages, edges=[("b", "m"), ("m", "f"), ("d", "f")]))
    assert result["cause"] == "filter_drop"
    assert result["verdicts"][0]["lost_at"] == "m:filter.meta"


def test_evidence_coverage_distinguishes_input_truncation():
    t = trace([S("b:retrieve.bm25", G1, G2)], gold=(G1, G2), answer_status="abstained", evidence=[G1])
    assert D.evidence_coverage(t) == {
        "gold": 2,
        "retrieved": 2,
        "supplied": 1,
        "missing_input_indices": [1],
        "status": "generation_input_incomplete",
    }
    t.evidence = [G1, G2]
    coverage = D.evidence_coverage(t)
    assert coverage and coverage["status"] == "complete"
    t.system_error = "timeout"
    assert D.evidence_coverage(t) is None
