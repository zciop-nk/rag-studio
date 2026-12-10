from rag_studio.application.query import _evidence, _precise_evidence
from rag_studio.domain.schemas import Candidate, PipelineSpec, ScoreType
from rag_studio.runtime.engine import Artifacts, ChunkRecord
from rag_studio.runtime.generate import parse_llm_answer


def spec() -> PipelineSpec:
    return PipelineSpec.model_validate(
        {
            "nodes": [
                {"id": "s", "type": "source.snapshot", "params": {}},
                {"id": "i", "type": "index.bm25", "params": {}},
                {"id": "q", "type": "query.input", "params": {}},
                {"id": "r", "type": "retrieve.bm25", "params": {}},
                {"id": "p", "type": "expand.parent", "params": {}},
                {"id": "f", "type": "filter.meta", "params": {"expr": {"page": {"eq": 1}}}},
                {"id": "a", "type": "answer.llm", "params": {}},
            ],
            "edges": [["s", "i"], ["i", "r"], ["q", "r"], ["r", "p"], ["p", "f"], ["f", "a"], ["q", "a"]],
            "lanes": {"offline": ["s", "i"], "online": ["q", "r", "p", "f", "a"]},
        }
    )


def test_context_is_not_misattributed_or_reintroduced_after_filter():
    art = Artifacts(
        offline_hash="fixture",
        corpus={
            "anchor": ChunkRecord("anchor", "시작 조건", {"revision_id": "r1", "page": 1}),
            "neighbor": ChunkRecord("neighbor", "정답 30일", {"revision_id": "r1", "page": 1}),
            "blocked": ChunkRecord("blocked", "다른 쪽", {"revision_id": "r1", "page": 2}),
            "other": ChunkRecord("other", "다른 리비전", {"revision_id": "r2", "page": 1}),
        },
    )
    cands = [Candidate(chunk_id="anchor", rank=1, score=1, score_type=ScoreType.BM25)]
    notes = [
        {
            "kind": "expansions",
            "stage": "p",
            "groups": [{"chunk_id": "anchor", "context": ["neighbor", "anchor", "blocked", "other", "neighbor"]}],
        }
    ]
    evidence = _precise_evidence(cands, art, notes, 1, spec())
    assert [(e.chunk_id, e.text) for e in evidence] == [("anchor", "시작 조건"), ("neighbor", "정답 30일")]
    assert parse_llm_answer("30일 [2]", evidence).citations == ["neighbor"]
    # The production default stays exactly as before until the candidate passes quality gates.
    assert _evidence(cands, art, notes, 1)[0].chunk_id == "anchor"
    assert parse_llm_answer("답 [3]", evidence).status == "error"
    assert [e.chunk_id for e in _precise_evidence(cands, art, notes, 1, spec(), max_evidence=1)] == ["anchor"]
    assert [e.chunk_id for e in _precise_evidence(cands, art, [], 1, spec())] == ["anchor"]
    assert [e.chunk_id for e in _precise_evidence(cands, art, [{**notes[0], "stage": "unrelated"}], 1, spec())] == [
        "anchor"
    ]
