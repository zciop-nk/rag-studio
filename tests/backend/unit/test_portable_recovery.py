from rag_studio.runtime import generate, portable_llm


def test_structured_recovery_requires_real_evidence_indices():
    evidence = [generate.EvidenceItem("c1", "연차 휴가는 15일입니다.")]
    parsed = portable_llm.parse_structured_recovery('{"answer":"15일","citations":[1]}', evidence)
    assert parsed.status == "answered" and parsed.citations == ["c1"]
    for raw in (
        '{"answer":"15일","citations":[]}',
        '{"answer":"15일","citations":[2]}',
        '{"answer":"15일","citations":[true]}',
        '{"answer":"15일 [2]","citations":[1]}',
        '{"answer":"근거 부족","citations":[1]}',
        'not JSON',
    ):
        assert portable_llm.parse_structured_recovery(raw, evidence).status == "error"
    assert portable_llm.parse_structured_recovery('{"answer":"","citations":[]}', evidence).status == "abstained"
