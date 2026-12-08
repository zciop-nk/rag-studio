"""STEP 04c: Sparse(TF-IDF), 질의 확장, 핵심어 재순위, 부모 문맥 확장 — 단위 + 전체 파이프라인 + API dry-run."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag_studio.app import create_app
from rag_studio.application import jobs
from rag_studio.application import pipelines as svc
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine
from rag_studio.runtime.dense import HashEmbedder
from rag_studio.runtime.fusion import rrf
from rag_studio.runtime.nodes import validate_spec
from rag_studio.runtime.sparse import SparseIndex
from rag_studio.runtime.tokenize import WhitespaceTokenizer
from rag_studio.settings import Settings


def test_sparse_tfidf_hand_values():
    # d0 "a b", d1 "a c" / idf(a)=ln(3/3)+1=1, idf(b)=idf(c)=ln(3/2)+1=1.405465
    idx = SparseIndex.build(["d0", "d1"], ["a b", "a c"], WhitespaceTokenizer())
    assert round(idx.idf["b"], 6) == round(math.log(1.5) + 1, 6) == 1.405465
    res = idx.search("b")
    # q=(b:1) · d0=(a:1, b:1.405465)/‖·‖ → 1.405465/√(1+1.405465²)=0.814802
    assert res[0][0] == "d0" and round(res[0][1], 6) == 0.814802
    assert idx.search("zzz") == []
    assert SparseIndex.from_json(idx.to_json()).search("b") == res


def test_expand_queries_keywords():
    qs = engine.expand_queries("작년 연차 휴가는 며칠이었나요?", 2)
    assert qs[0] == "작년 연차 휴가는 며칠이었나요?" and len(qs) == 2
    assert "휴가" in qs[1] and "는" not in qs[1].split()
    assert engine.expand_queries("휴가", 1) == ["휴가"]


def test_rerank_lexical_coverage_then_original_order():
    cands = [("a", "출장비 정산 지침"), ("b", "연차 휴가는 15일"), ("c", "연차 휴가 이월 규정 휴가")]
    res = engine.rerank_lexical("연차 휴가 이월", cands, "kiwi")
    assert [c for c, _ in res] == ["c", "b", "a"]
    assert res[0][1] == 1.0 and res[-1][1] == 0.0


def test_rerank_rank_blend_preserves_original_at_zero_weight():
    candidates = [("a", "rare term"), ("b", "rare term common boilerplate"), ("c", "common boilerplate")]
    zero = engine.rerank_lexical("rare term common", candidates, "char_bigram", "rank_blend", 0.0)
    assert [cid for cid, _ in zero] == ["a", "b", "c"]
    blended = engine.rerank_lexical("rare term common", candidates, "char_bigram", "rank_blend", 0.25)
    assert blended[0][0] == "a"
    assert {cid for cid, _ in blended} == {"a", "b", "c"}
    legacy = engine.rerank_lexical("rare term common", candidates, "char_bigram")
    assert legacy[0][0] == "b"


def test_expand_parent_merges_neighbors_and_records_context():
    corpus = {f"r1-{i}": engine.ChunkRecord(f"r1-{i}", f"t{i}", {"revision_id": "r1", "seq": i}) for i in range(6)}
    corpus["x"] = engine.ChunkRecord("x", "other", {"revision_id": "r2", "seq": 0})
    kept, groups = engine.expand_parent(["r1-2", "r1-3", "x", "r1-5"], corpus, window=1)
    assert kept == ["r1-2", "x", "r1-5"]  # r1-3은 r1-2와 같은 부모 문맥 → 묶임
    g0 = groups[0]
    assert g0["context"] == ["r1-1", "r1-2", "r1-3"] and g0["merged"] == ["r1-3"]
    assert groups[2]["context"] == ["r1-4", "r1-5"]
    assert engine.expand_parent(["r1-2", "r1-3"], corpus, window=0)[0] == ["r1-2", "r1-3"]


def full_spec() -> dict:
    return {
        "schema_version": 1,
        "nodes": [
            {"id": "src", "type": "source.snapshot", "params": {}},
            {"id": "bi", "type": "index.bm25", "params": {"tokenizer": "kiwi"}},
            {"id": "si", "type": "index.sparse", "params": {}},
            {"id": "di", "type": "index.dense", "params": {"embedder": "hash"}},
            {"id": "q", "type": "query.input", "params": {}},
            {"id": "qx", "type": "query.expand", "params": {"max_queries": 2}},
            {"id": "b", "type": "retrieve.bm25", "params": {"k": 10}},
            {"id": "sp", "type": "retrieve.sparse", "params": {"k": 10}},
            {"id": "d", "type": "retrieve.dense", "params": {"k": 10}},
            {"id": "f", "type": "fuse.rrf", "params": {"top": 8}},
            {"id": "rr", "type": "rerank.lexical", "params": {"top": 5}},
            {"id": "pc", "type": "expand.parent", "params": {"window": 1}},
        ],
        "edges": [
            ["src", "bi"],
            ["src", "si"],
            ["src", "di"],
            ["q", "qx"],
            ["qx", "b"],
            ["bi", "b"],
            ["qx", "sp"],
            ["si", "sp"],
            ["qx", "d"],
            ["di", "d"],
            ["b", "f"],
            ["sp", "f"],
            ["d", "f"],
            ["qx", "rr"],
            ["f", "rr"],
            ["rr", "pc"],
        ],
        "lanes": {"offline": ["src", "bi", "si", "di"], "online": ["q", "qx", "b", "sp", "d", "f", "rr", "pc"]},
    }


def test_full_pipeline_engine():
    spec = PipelineSpec.model_validate(full_spec())
    assert validate_spec(spec) == []
    corpus = [
        engine.ChunkRecord(f"c{i}", t, {"revision_id": "r", "seq": i})
        for i, t in enumerate(
            [
                "연차 휴가는 15일이다.",
                "연차는 이월하지 않는다.",
                "출장비는 실비 정산.",
                "USB 사용 금지.",
                "재택근무 주 2회.",
            ]
        )
    ]
    art = engine.build_offline(spec, corpus, lambda n: HashEmbedder())
    cands, stages, notes = engine.run_online(spec, art, "연차 휴가는 며칠인가요?", lambda n: HashEmbedder())
    kinds = [s.name.split(":")[1] for s in stages]
    assert set(kinds[:3]) == {"retrieve.bm25", "retrieve.sparse", "retrieve.dense"}  # 같은 깊이는 노드 ID 순
    assert kinds[3:] == ["fuse.rrf", "rerank.lexical", "expand.parent"]
    assert stages[0].candidates[0].score_type.value == "rrf"  # 질의 2개 → 검색 단계 안에서 RRF
    assert cands[0].chunk_id == "c0"
    q = next(n for n in notes if n["kind"] == "queries")
    assert len(q["queries"]) == 2
    exp = next(n for n in notes if n["kind"] == "expansions")
    assert exp["groups"][0]["context"] == ["c0", "c1"]


@pytest.fixture
def client(tmp_path: Path, migrated_url: str):
    app = create_app(
        Settings(data_dir=tmp_path / "d", database_url=migrated_url, static_dir=tmp_path, run_worker=False)
    )
    return TestClient(app), app


def test_api_dry_run_reports_queries_and_expansions(client):
    c, app = client
    pid = c.post("/api/v1/projects", json={"name": "P"}).json()["data"]["id"]
    text = "\n\n".join(f"제{i}조 연차 휴가 규정 문단 {i}. 직원은 매년 15일의 연차를 받는다." for i in range(8))
    c.post(f"/api/v1/projects/{pid}/sources", files=[("files", ("휴가.txt", text.encode()))])
    jobs.run_pending(app.state.db, app.state.files)
    c.post(f"/api/v1/projects/{pid}/snapshots", json={"chunk_config": {"max_chars": 60, "overlap_chars": 0}})
    jobs.run_pending(app.state.db, app.state.files)
    c.put(f"/api/v1/projects/{pid}/pipelines/default/draft", json=full_spec())
    c.post(f"/api/v1/projects/{pid}/indexes", json={})
    jobs.run_pending(app.state.db, app.state.files)
    idx = c.get(f"/api/v1/projects/{pid}/indexes").json()["data"][0]
    assert idx["status"] == "ready" and {m["kind"] for m in idx["models"]} == {"bm25", "sparse", "dense"}
    out = c.post(f"/api/v1/projects/{pid}/pipelines/default:dry-run", json={"question": "연차 휴가는 며칠?"}).json()[
        "data"
    ]
    assert out["status"] == "ok" and len(out["queries"]) == 2
    assert out["expansions"] and all(len(g["context"]) >= 1 for g in out["expansions"])
    assert len(out["candidates"]) <= 5
    assert svc.node_types()  # 레지스트리 노출


def test_weighted_rrf_is_opt_in_and_zero_branch_excluded():
    lists = [["a", "c"], ["b", "c"]]
    assert rrf(lists) == rrf(lists, weights=[1.0, 1.0])
    assert [cid for cid, _ in rrf(lists, weights=[2.0, 0.0])] == ["a", "c"]
    assert [cid for cid, _ in rrf(lists, weights=[0.0, 2.0])] == ["b", "c"]
    assert rrf(lists, weights=[0.5, 1.5])[0][0] == "c"
    for weights in ([0.0, 0.0], [-1.0, 2.0], [float("nan"), 1.0], [1.0]):
        with pytest.raises(ValueError):
            rrf(lists, weights=weights)


def test_weighted_rrf_real_graph_and_invalid_branch_count():
    raw = full_spec()
    next(n for n in raw["nodes"] if n["id"] == "f")["params"]["dense_weight"] = 0.75
    assert any(x["code"] == "FUSION_WEIGHT_INPUT" for x in validate_spec(PipelineSpec.model_validate(raw)))
    remove = {"si", "sp", "rr", "pc", "qx"}
    raw["nodes"] = [n for n in raw["nodes"] if n["id"] not in remove]
    raw["edges"] = [edge for edge in raw["edges"] if not set(edge) & remove] + [["q", "b"], ["q", "d"]]
    for lane in ("offline", "online"):
        raw["lanes"][lane] = [nid for nid in raw["lanes"][lane] if nid not in remove]
    spec = PipelineSpec.model_validate(raw)
    assert not validate_spec(spec)
    corpus = [
        engine.ChunkRecord("a", "alpha bravo"),
        engine.ChunkRecord("b", "beta delta"),
        engine.ChunkRecord("c", "alpha beta"),
    ]
    art = engine.build_offline(spec, corpus, lambda _: HashEmbedder())
    candidates, stages, _ = engine.run_online(spec, art, "alpha bravo", lambda _: HashEmbedder())
    by_type = {stage.name.split(":")[1]: [c.chunk_id for c in stage.candidates] for stage in stages}
    expected = rrf([by_type["retrieve.bm25"], by_type["retrieve.dense"]], weights=[0.5, 1.5])
    assert [c.chunk_id for c in candidates] == [cid for cid, _ in expected]
