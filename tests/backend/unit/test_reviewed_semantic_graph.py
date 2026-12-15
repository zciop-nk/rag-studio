from rag_studio.runtime.semantic_graph import edge_id, fuse_reviewed, reviewed_expansion


def edge(a, b, cid, status="reviewed"):
    item = {
        "subject_id": a,
        "object_id": b,
        "relation": "related_to",
        "chunk_id": cid,
        "char_start": 0,
        "char_end": 10,
        "quote": a + b,
        "status": status,
    }
    return {**item, "id": edge_id(item)}


def test_reviewed_expansion_two_hops_and_scope():
    graph = {
        "edges": [
            edge("alice", "python", "a"),
            edge("python", "library", "b"),
            edge("library", "other", "c"),
            edge("alice", "fake", "d", "unverified_draft"),
            edge("alice", "secret", "e"),
        ]
    }
    rows = reviewed_expansion(graph, "What does Alice use?", {"a", "b", "c", "d"})
    assert [(e["chunk_id"], e["hop"]) for e in rows] == [("a", 1), ("b", 2)]
    assert reviewed_expansion(graph, "Malice", {"a"}) == []
    assert fuse_reviewed(["x", "b"], rows, 3)[0][0] == "b"
    assert fuse_reviewed(["x"], [], 3) == []


def test_reviewed_expansion_prioritizes_specific_entity_before_cap():
    crowded = [edge("ab", f"other{i}", f"noise{i}") for i in range(40)]
    target = edge("long exact entity", "answer", "target")
    graph = {"edges": [*crowded, target]}
    rows = reviewed_expansion(graph, "ab and long exact entity?", {e["chunk_id"] for e in graph["edges"]})
    assert len(rows) == 30
    assert rows[0]["chunk_id"] == "target"
