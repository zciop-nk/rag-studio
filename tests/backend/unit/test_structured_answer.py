import pytest

from rag_studio.runtime.generate import EvidenceItem
from rag_studio.runtime.structured_answer import parse, schema

EVIDENCE = [EvidenceItem("a", "Paris is in France."), EvidenceItem("b", "Lyon is in France.")]


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ('{"status":"answered","answer":"Paris","citations":[3]}', "CITATION_FORGED"),
        ('{"status":"answered","answer":"Paris","citations":[true]}', "CITATION_FORGED"),
        ('{"status":"answered","answer":"Paris","citations":[]}', "CITATION_MISSING"),
        ('{"status":"answered","answer":"","citations":[1]}', "INVALID_SCHEMA"),
        ('{"status":"abstained","answer":"Paris","citations":[]}', "INVALID_SCHEMA"),
        ('{"status":"answered","answer":"Paris","citations":[1],"extra":true}', "INVALID_SCHEMA"),
        ('{"status":"answered","answer":"A","answer":"B","citations":[1]}', "INVALID_JSON"),
        ("not JSON", "INVALID_JSON"),
    ],
)
def test_structured_rejects_invalid(raw, code):
    r = parse(raw, EVIDENCE)
    assert r.status == "error" and r.answer is None and not r.citations
    assert r.error is not None and r.error["code"] == code


def test_structured_valid_answer_and_abstain():
    result = parse('{"status":"answered","answer":"Paris","citations":[2,1,2]}', EVIDENCE)
    assert result.status == "answered" and result.answer == "Paris" and result.citations == ["b", "a"]
    result = parse('{"status":"abstained","answer":"","citations":[]}', EVIDENCE)
    assert result.status == "abstained" and not result.citations
    assert schema(2)["properties"]["citations"]["items"]["maximum"] == 2
