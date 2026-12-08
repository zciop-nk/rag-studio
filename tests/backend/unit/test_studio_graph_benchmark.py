"""Graph benchmark: actual runtime rankings, judged topic coverage, paired differences."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from rag_studio.runtime import engine
from rag_studio.runtime.nodes import validate_spec


def test_graph_benchmark_real_engine_and_paired_scores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    bench = importlib.import_module("studio_graph_benchmark")
    corpus = [
        engine.ChunkRecord("a", "alpha beta beta"),
        engine.ChunkRecord("b", "alpha gamma"),
        engine.ChunkRecord("c", "delta"),
    ]
    queries = [("q1", "alpha beta"), ("q2", "unmatched")]
    qrels = tmp_path / "qrels.txt"
    qrels.write_text("q1 0 a 1\nq2 0 c 1\n", encoding="utf-8")
    baseline = None
    for name in bench.CANDIDATES:
        spec = bench.graph(name)
        assert not validate_spec(spec)
        art = engine.build_offline(spec, corpus)
        run_path = tmp_path / f"{name}.trec"
        traces = bench.search_all(spec, art, queries, run_path)
        assert traces["q1"]["final"]
        assert traces["q2"]["final"] == []
        local, details = bench.score_run(qrels, run_path, "tiny", ["a", "b", "c"], traces)
        assert local["per_domain"]["tiny"]["topics"] == 2
        assert details["q2"]["ndcg_at_10"] == 0
        assert details["q2"]["gold_not_found_at_any_stage"] == ["c"]
        if baseline is None:
            baseline = details
        comparison = bench.paired(baseline, details)
        assert comparison["improved"] + comparison["worsened"] + comparison["unchanged"] == 2
        with pytest.raises(ValueError, match="identical judged queries"):
            bench.paired(baseline, {"q1": details["q1"]})
