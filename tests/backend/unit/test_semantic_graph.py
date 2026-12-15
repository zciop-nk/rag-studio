from rag_studio.runtime.semantic_graph import search, validate_edges


def test_rejects_hallucinated_quotes_and_keeps_offsets():
    chunk = {
        "id": "c",
        "document_id": "d",
        "revision_id": "r",
        "page": 2,
        "char_start": 10,
        "text": "Intro. Alice uses Python.",
    }
    good = {"subject": "Alice", "relation": "uses", "object": "Python", "quote": "Alice uses Python."}
    bad = {**good, "quote": "Alice uses Ruby."}
    edges = validate_edges([good, bad, {**good, "relation": "unknown"}], chunk)
    assert len(edges) == 1
    assert edges[0]["char_start"] == 17
    assert edges[0]["status"] == "unverified_draft"
    assert search({"edges": edges}, "alice") == edges
    assert search({"edges": edges}, "ruby") == []


def test_ambiguous_quote_rejected():
    chunk = {"text": "Alice uses Python. Alice uses Python."}
    row = {"subject": "Alice", "relation": "uses", "object": "Python", "quote": "Alice uses Python."}
    assert validate_edges([row], chunk) == []
