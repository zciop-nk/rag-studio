import json

import pytest

from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import artifacts, engine, evidence_graph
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


def test_document_name_alias_targets_first_chunk_and_rejects_ambiguity():
    records = {
        "a": engine.ChunkRecord("a", "Manual\n참조: 규정 B"),
        "b": engine.ChunkRecord("b", "본문 시작", {"document": "규정 B.pdf", "seq": 0}),
        "c": engine.ChunkRecord("c", "다음 문단", {"document": "규정 B.pdf", "seq": 1}),
        "d": engine.ChunkRecord("d", "Other"),
    }
    titles = evidence_graph.build_titles(records, metadata_titles=True)
    ids, _ = evidence_graph.expand(records, ["a", "d"], 2, 1, 2, 1, titles=titles)
    assert ids == ["a", "b"]
    records["duplicate"] = engine.ChunkRecord("duplicate", "Other source", {"document": "규정 B.docx", "seq": 0})
    titles = evidence_graph.build_titles(records, metadata_titles=True)
    assert titles["규정 b"] is None
    ids, _ = evidence_graph.expand(records, ["a", "d"], 2, 1, 2, 1, titles=titles)
    assert ids == ["a", "d"]


def test_graph_title_index_reused_only_within_artifact():
    spec = graph_spec("retrieve.graph")
    records = [
        engine.ChunkRecord("a", "Orchid expedition\nSee also: Ada Lovelace"),
        engine.ChunkRecord("b", "Ada Lovelace\nBiography."),
    ]
    art = engine.build_offline(spec, records)
    first, _, before = engine.run_online(spec, art, "Orchid expedition")
    second, _, after = engine.run_online(spec, art, "Orchid expedition")
    assert first == second
    assert before[-1]["title_index_reused"] is False
    assert after[-1]["title_index_reused"] is True
    fresh = engine.build_offline(spec, records[:1])
    _, _, notes = engine.run_online(spec, fresh, "Orchid expedition")
    assert notes[-1]["title_index_reused"] is False
    assert not notes[-1]["added"]


def test_persisted_graph_roundtrip_and_source_validation():
    raw = graph_spec("retrieve.graph").model_dump(mode="json")
    raw["nodes"].append({"id": "g", "type": "index.graph", "params": {"metadata_titles": True}})
    raw["nodes"][-2]["type"] = "retrieve.graph_indexed"
    raw["edges"] += [["s", "g"], ["g", "r"]]
    raw["lanes"]["offline"].append("g")
    spec = PipelineSpec.model_validate(raw)
    records = [
        engine.ChunkRecord("a", "Orchid expedition\nSee also: Ada Lovelace"),
        engine.ChunkRecord("b", "Ada Lovelace\nBiography."),
        engine.ChunkRecord("c", "Orchid expedition notes."),
        engine.ChunkRecord("d", "Orchid expedition summary."),
    ]
    art = engine.build_offline(spec, records)
    data = evidence_graph.encode_edges(art.graphs["g"])
    assert evidence_graph.decode_edges(data, art.corpus) == art.graphs["g"]
    restored = artifacts.load(
        lambda name: {
            "i.bm25.json": art.bm25["i"].to_json().encode(),
            "g.graph.json": data,
            "corpus.json": json.dumps([{"id": r.id, "text": r.text, "meta": r.meta} for r in records]).encode(),
        }[name],
        [{"node": "i", "kind": "bm25"}, {"node": "g", "kind": "graph"}],
        art.offline_hash,
    )
    first, _, _ = engine.run_online(spec, art, "Orchid expedition")
    second, _, notes = engine.run_online(spec, restored, "Orchid expedition")
    assert first == second and notes[-1]["index_mode"] == "persisted"
    with pytest.raises(ValueError, match="provenance"):
        evidence_graph.decode_edges(data, {**art.corpus, "a": engine.ChunkRecord("a", "changed text")})


@pytest.mark.parametrize("change", ["target", "relation", "malformed_target", "duplicate"])
def test_persisted_graph_rejects_forged_relations(change):
    records = {
        "a": engine.ChunkRecord("a", "Manual\nSee also: Ada Lovelace"),
        "b": engine.ChunkRecord("b", "Ada Lovelace\nBiography."),
        "c": engine.ChunkRecord("c", "Unrelated\nContent."),
    }
    edges = evidence_graph.build_edges(records)
    assert edges["a"]
    if change == "target":
        edges["a"][0]["target"] = "c"
    elif change == "relation":
        edge = edges["a"][0]
        edge["relation"] = (
            "literal_title_mention" if edge["relation"] == "explicit_reference" else "explicit_reference"
        )
    elif change == "malformed_target":
        edges["a"][0]["target"] = []
    else:
        edges["a"].append(dict(edges["a"][0]))
    with pytest.raises(ValueError, match="graph"):
        evidence_graph.decode_edges(evidence_graph.encode_edges(edges), records)


def test_persisted_graph_rejects_mixed_alias_modes():
    records = {
        "a": engine.ChunkRecord("a", "Manual\n참조: 규정 B"),
        "b": engine.ChunkRecord("b", "규정 B\nContent."),
        "c": engine.ChunkRecord("c", "Other", {"document": "규정 B.pdf", "seq": 0}),
        "d": engine.ChunkRecord("d", "Another manual\n참조: 규정 E"),
        "e": engine.ChunkRecord("e", "내용", {"document": "규정 E.pdf", "seq": 0}),
    }
    plain = evidence_graph.build_edges(records)
    aliased = evidence_graph.build_edges(records, metadata_titles=True)
    assert "a" in plain and "d" in aliased
    mixed = {"a": plain["a"], "d": aliased["d"]}
    with pytest.raises(ValueError, match="relation provenance"):
        evidence_graph.decode_edges(evidence_graph.encode_edges(mixed), records)
