from rag_studio.runtime import focused_answer, generate


def test_focus_and_span_validation():
    ev = [
        generate.EvidenceItem("a", "연차 휴가 일수는 15일이다. 퇴직 안내는 별도 문서에 있다."),
        generate.EvidenceItem("b", "주차장은 지하에 있다."),
    ]
    selected = focused_answer.focus("연차 휴가 일수는?", ev)
    assert selected and selected[0].chunk_id == "a"
    assert focused_answer.parse("15일 [1]", selected).answer == "15일"
    assert focused_answer.parse("30일 [1]", selected).status == "error"
    assert focused_answer.parse("15일 [9]", selected).status == "error"
    assert focused_answer.parse("근거 부족", selected).status == "abstained"
