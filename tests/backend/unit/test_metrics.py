"""STEP 06 지표: 3문항 수기 계산 fixture 일치(완료 조건), 실패 0 vs N/A vs 제외 분모, 중복 gold 미계산, 보류·인용·분위수."""

from __future__ import annotations

import math

import pytest

from rag_studio.domain.schemas import Locator
from rag_studio.runtime import metrics as M


def L(s: int, e: int, rev: str = "r") -> Locator:
    return Locator(document_id="d", revision_id=rev, page=1, char_start=s, char_end=e)


G1, G2, G3 = L(0, 50), L(100, 150), L(200, 250)
IRR = L(500, 600)

# ---------------------------------------------------------------- 수기 계산 fixture (k=3)
# Q1 gold {G1,G2}, 후보 [G1 겹침, 무관, G2 겹침]
#   Recall 2/2=1, Hit 1, P@3 2/3, MRR 1/1=1, AP=(1/2)(1/1 + 2/3)=0.833333
#   DCG=1/log2(2)+1/log2(4)=1.5, IDCG=1+1/log2(3)=1.630930 → nDCG 0.919721
# Q2 gold {G3}, 후보 [무관, 무관, G3 겹침, G3 겹침(중복)]
#   Recall 1, Hit 1, P@3 1/3, MRR 1/3, AP=(1/1)(1/3)=0.333333, nDCG=(1/log2(4))/1=0.5
# Q3 실행 실패(시간 초과) → 모든 지표 0점, 분모 포함
# Q4 답변 불가 → 제외 / Q5 후보 위치 없음(answer-only) → N/A
# 평균(분모 3 = Q1·Q2·Q3): Recall 0.666667 · Hit 0.666667 · P@3 0.333333 · MRR 0.444444 · MAP 0.388889 · nDCG 0.473240
CASES = [
    M.CaseInput("q1", True, [G1, G2], [L(10, 40), IRR, L(120, 300)]),
    M.CaseInput("q2", True, [G3], [IRR, L(700, 800), L(240, 260), L(200, 210)]),
    M.CaseInput("q3", True, [G1], None, failed=True, failure_reason="timeout"),
    M.CaseInput("q4", False, [], [G1]),
    M.CaseInput("q5", True, [G1], None),
]
HAND_Q = {
    "q1": {"recall": 1.0, "hit": 1.0, "precision": 0.666667, "mrr": 1.0, "map": 0.833333, "ndcg": 0.919721},
    "q2": {"recall": 1.0, "hit": 1.0, "precision": 0.333333, "mrr": 0.333333, "map": 0.333333, "ndcg": 0.5},
}
HAND_MEAN = {
    "recall": 0.666667,
    "hit": 0.666667,
    "precision": 0.333333,
    "mrr": 0.444444,
    "map": 0.388889,
    "ndcg": 0.473240,
}


def test_hand_fixture_per_case_and_mean():
    results, per_case = M.aggregate(CASES, k=3)
    for cid, exp in HAND_Q.items():
        for m, v in exp.items():
            assert round(per_case[cid][m].value or 0.0, 6) == v, (cid, m)
    for m, v in HAND_MEAN.items():
        r = results[m]
        assert round(r.value or 0.0, 6) == v, m
        assert (r.n, r.eligible, r.scored, r.failed, r.unsupported, r.excluded) == (5, 3, 2, 1, 1, 1), m
    assert round(1 / math.log2(3), 6) == 0.63093  # IDCG 둘째 항 확인


def test_failed_is_zero_not_na_and_unsupported_is_na():
    _, per = M.aggregate(CASES, k=3)
    assert per["q3"]["recall"].status.value == "failed" and per["q3"]["recall"].value == 0.0
    assert per["q5"]["recall"].status.value == "unsupported" and per["q5"]["recall"].value is None
    assert per["q4"]["recall"].status.value == "excluded"
    only_na = M.aggregate([CASES[4]], k=3)[0]["ndcg"]
    assert only_na.value is None and only_na.unsupported == 1  # 전부 N/A면 값은 —(None)


def test_duplicate_gold_not_double_counted():
    res = M.case_scores([L(0, 10), L(5, 20), L(20, 30)], [L(0, 50)], k=3)
    assert res["precision"] == pytest.approx(1 / 3)  # 같은 gold를 세 후보가 찾아도 관련은 1개
    assert res["recall"] == 1.0 and res["ndcg"] == 1.0


def test_other_revision_does_not_match():
    assert M.case_scores([L(0, 50, rev="r2")], [L(0, 50)], k=1)["recall"] == 0.0


def test_abstention_and_citation_and_percentile():
    r = M.abstention_accuracy(
        [
            (False, "abstained", False),
            (True, "answered", False),
            (True, "abstained", False),
            (False, None, True),
            (True, "error", False),
        ]
    )
    assert (r.n, r.scored, r.failed) == (5, 3, 2) and r.value == pytest.approx(2 / 5)  # 오류는 보류로 세지 않음
    c = M.citation_validity([(True, True), (True, False), (False, True)])
    assert c.value == 0.5 and c.excluded == 1
    assert M.percentile([10, 20, 30, 40], 0.5) == 25 and M.percentile([10, 20, 30, 40], 0.95) == pytest.approx(38.5)
    assert M.percentile([], 0.5) is None
