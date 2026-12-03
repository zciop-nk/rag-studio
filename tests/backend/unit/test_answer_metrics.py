from rag_studio.runtime.answer_metrics import text_values


def test_text_match_and_partial_overlap():
    same = text_values(" ＡＢ 12 ", "ab12", True, None, None)
    assert same["answer_exact_match"].value == 1
    assert same["answer_char_f1"].value == 1
    diff = text_values("가가나", "가나다", True, None, None)
    assert diff["answer_exact_match"].value == 0
    assert diff["answer_char_f1"].value == 2 / 3


def test_text_denominators_and_errors():
    for answer, reference, answerable, status, error, expected in [
        (None, "정답", True, None, None, "unsupported"),
        (None, "정답", True, "abstained", None, "scored"),
        (None, "정답", True, None, "TIMEOUT", "failed"),
        ("답", None, True, None, None, "excluded"),
        ("답", "정답", False, None, None, "excluded"),
    ]:
        values = text_values(answer, reference, answerable, status, error)
        assert all(v.status.value == expected for v in values.values())
    assert text_values(None, "정답", True, "abstained", None)["answer_char_f1"].value == 0
