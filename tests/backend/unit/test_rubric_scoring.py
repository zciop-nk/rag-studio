from rag_studio.application.rubric_scoring import fact_coverage, page_coverage


def test_fact_and_page_proxy():
    assert fact_coverage("용지 20 매", ["20매", "양면"]) == 0.5
    assert fact_coverage(None, ["20매"]) is None
    assert fact_coverage("20매", []) is None
    assert page_coverage({("manual.pdf", 1), ("manual.pdf", 2)}, {("manual.pdf", 2)}) == 0.5
    assert page_coverage({("manual.pdf", 1)}, None) is None
    assert page_coverage({("manual.pdf", 1)}, set()) == 0
