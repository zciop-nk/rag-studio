from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine, evidence_graph
from rag_studio.runtime.nodes import validate_spec


def graph_spec(kind: str) -> PipelineSpec:
    return PipelineSpec.model_validate(
        {
            "nodes": [
                {"id": "s", "type": "source.snapshot", "params": {}},
                {"id": "i", "type": "index.bm25", "params": {"tokenizer": "char_bigram"}},
                {"id": "q", "type": "query.input", "params": {}},
                {"id": "r", "type": kind, "params": {"k": 3}},
            ],
            "edges": [["s", "i"], ["i", "r"], ["q", "r"]],
            "lanes": {"offline": ["s", "i"], "online": ["q", "r"]},
        }
    )


def test_graph_source_edges_and_cycle():
    records = {
        "a": engine.ChunkRecord("a", "Manual A\n참조: 규정 B"),
        "b": engine.ChunkRecord("b", "규정 B\n참조: 규정 C"),
        "c": engine.ChunkRecord("c", "규정 C\n참조: Manual A"),
        "d": engine.ChunkRecord("d", "Other manual"),
        "e": engine.ChunkRecord("e", "Other instructions"),
    }
    ids, detail = evidence_graph.expand(records, ["a", "d", "e"], 3, 1, 2, 2)
    assert ids == ["a", "b", "c"]
    assert [p["target"] for p in detail["paths"]] == ["b", "c"]
    for path in detail["paths"]:
        for edge in path["edges"]:
            assert records[edge["source"]].text[edge["start"] : edge["end"]] == edge["text"]


def test_ambiguous_titles_and_unknown_targets_are_not_used():
    records = {
        "a": engine.ChunkRecord("a", "Manual\nSee also: Ada Lovelace"),
        "b": engine.ChunkRecord("b", "Ada Lovelace\nOne"),
        "c": engine.ChunkRecord("c", "Ada Lovelace\nTwo"),
    }
    ids, detail = evidence_graph.expand(records, ["a"], 3, 1, 2, 2)
    assert ids == ["a"] and detail["added"] == []


def test_graph_runtime_is_opt_in_and_preserves_top_two():
    records = [
        engine.ChunkRecord("a", "Orchid expedition origin. It was led by Ada Lovelace."),
        engine.ChunkRecord("b", "Orchid expedition origin notes."),
        engine.ChunkRecord("c", "Orchid expedition other summary."),
        engine.ChunkRecord("target", "Ada Lovelace\nMathematician."),
    ]
    old = graph_spec("retrieve.bm25")
    new = graph_spec("retrieve.graph")
    assert not validate_spec(new)
    art = engine.build_offline(old, records)
    before, _, _ = engine.run_online(old, art, "Orchid expedition origin")
    after, _, notes = engine.run_online(new, art, "Orchid expedition origin")
    assert [c.chunk_id for c in before[:2]] == [c.chunk_id for c in after[:2]]
    assert after[-1].chunk_id == "target"
    assert notes[-1]["kind"] == "evidence_graph"
