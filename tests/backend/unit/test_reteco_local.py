"""RETECO 로컬 파일 전체 흐름: 실제 FTS5와 native nDCG@10."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from rag_studio.runtime.reteco_local import build_fts, run_release, search, search_rank, topics


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def test_local_release_two_domains_includes_missing_topics(tmp_path: Path):
    data = tmp_path / "data"
    for name in ("a", "b"):
        folder = data / "track1_tempo" / name
        folder.mkdir(parents=True)
        write_jsonl(
            folder / "documents.jsonl",
            [{"id": "gold", "content": "annual holiday entitlement"}, {"id": "other", "content": "travel expenses"}],
        )
        write_jsonl(
            folder / "examples_dev.jsonl",
            [{"id": "q1", "query": "annual holiday"}, {"id": "q2", "query": "xyzunknown"}],
        )
        (folder / "qrels_dev.txt").write_text("q1 0 gold 1\nq2 0 other 1\n", encoding="utf-8")
    out = tmp_path / "out"
    result = run_release(data, out, "1a", "dev")
    assert result["status"] == "completed"
    assert result["macro_ndcg_cut_10"] == pytest.approx(0.5)
    assert result["organizer_verified"] is False and result["official_baseline"] is False
    assert result["per_domain"]["a"]["topics_with_results"] == 1
    assert result["per_domain"]["a"]["topics"] == 2
    assert (out / "track1_tempo/a/run_1a_dev.trec").read_text().startswith("q1 Q0 gold 1 ")
    assert json.loads((out / "report.json").read_text()) == result
    assert not list(out.glob("rs-reteco-*"))
    parallel = run_release(data, tmp_path / "parallel", "1a", "dev", workers=2)
    assert parallel["macro_ndcg_cut_10"] == result["macro_ndcg_cut_10"]
    for domain in ("a", "b"):
        assert parallel["per_domain"][domain]["run_sha256"] == result["per_domain"][domain]["run_sha256"]
    with pytest.raises(FileExistsError):
        run_release(data, out, "1a", "dev")


def test_step_and_conversation_topic_id_and_history(tmp_path: Path):
    steps = tmp_path / "steps.jsonl"
    write_jsonl(steps, [{"query": "original", "steps": [{"step_id": "q_step_1", "step_instruction": "before 2020"}]}])
    assert list(topics(steps, "1b", False)) == [("q_step_1", "original\n\nStep: before 2020")]
    conv = tmp_path / "benchmark.json"
    conv.write_text(
        json.dumps([{"id": "c1", "turns": [{"turn_id": 2, "query": "when?", "conversation_history": "annual leave"}]}]),
        encoding="utf-8",
    )
    assert list(topics(conv, "2a", False)) == [("c1_turn_2", "when?")]
    assert list(topics(conv, "2a", True)) == [("c1_turn_2", "when?\n\nConversation History:\nannual leave")]


def test_local_release_rejects_missing_judged_topic(tmp_path: Path):
    folder = tmp_path / "data" / "track1_tempo" / "a"
    folder.mkdir(parents=True)
    write_jsonl(folder / "documents.jsonl", [{"id": "d", "content": "text"}])
    write_jsonl(folder / "examples_dev.jsonl", [{"id": "q", "query": "text"}])
    (folder / "qrels_dev.txt").write_text("missing 0 d 1\n", encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="absent"):
        run_release(tmp_path / "data", out, "1a", "dev")
    assert json.loads((out / "report.json").read_text())["status"] == "failed"


def test_cached_index_exact_run_and_invalidation(tmp_path: Path):
    data = tmp_path / "data"
    folder = data / "track1_tempo" / "a"
    folder.mkdir(parents=True)
    corpus = folder / "documents.jsonl"
    write_jsonl(corpus, [{"id": "a", "content": "annual leave"}, {"id": "b", "content": "annual leave"}])
    write_jsonl(folder / "examples_dev.jsonl", [{"id": "q", "query": "annual leave"}])
    (folder / "qrels_dev.txt").write_text("q 0 b 1\n", encoding="utf-8")
    cache = tmp_path / "cache"
    cold = run_release(data, tmp_path / "cold", "1a", "dev")
    first = run_release(data, tmp_path / "first", "1a", "dev", cache=cache)
    warm = run_release(data, tmp_path / "warm", "1a", "dev", cache=cache)
    rows = [r["per_domain"]["a"] for r in (cold, first, warm)]
    assert len({row["run_sha256"] for row in rows}) == 1
    assert len({row["ndcg_cut_10"] for row in rows}) == 1
    assert [row["index_reused"] for row in rows] == [False, False, True]
    write_jsonl(corpus, [{"id": "b", "content": "annual leave"}])
    changed = run_release(data, tmp_path / "changed", "1a", "dev", cache=cache)
    assert changed["per_domain"]["a"]["index_reused"] is False
    assert changed["per_domain"]["a"]["documents"] == 1
    assert len(list(cache.glob("*/manifest.json"))) == 2


def test_cache_corruption_fails_closed(tmp_path: Path):
    data = tmp_path / "data"
    folder = data / "track1_tempo" / "a"
    folder.mkdir(parents=True)
    write_jsonl(folder / "documents.jsonl", [{"id": "d", "content": "text"}])
    write_jsonl(folder / "examples_dev.jsonl", [{"id": "q", "query": "text"}])
    (folder / "qrels_dev.txt").write_text("q 0 d 1\n", encoding="utf-8")
    cache = tmp_path / "cache"
    run_release(data, tmp_path / "first", "1a", "dev", cache=cache)
    db = next(cache.glob("*/corpus.db"))
    with db.open("ab") as stream:
        stream.write(b"corrupt")
    with pytest.raises(ValueError, match="invalid index cache"):
        run_release(data, tmp_path / "corrupt", "1a", "dev", cache=cache)


def test_resume_checkpoint_reuses_valid_and_repairs_corrupt_run(tmp_path: Path):
    data = tmp_path / "data"
    for domain in ("a", "b"):
        folder = data / "track1_tempo" / domain
        folder.mkdir(parents=True)
        write_jsonl(folder / "documents.jsonl", [{"id": "d", "content": "text"}])
        write_jsonl(folder / "examples_dev.jsonl", [{"id": "q", "query": "text"}])
        (folder / "qrels_dev.txt").write_text("q 0 d 1\n", encoding="utf-8")
    out = tmp_path / "out"
    first = run_release(data, out, "1a", "dev", workers=2)
    damaged = out / "track1_tempo/b/run_1a_dev.trec"
    damaged.write_text("corrupt", encoding="utf-8")
    resumed = run_release(data, out, "1a", "dev", resume=True)
    assert resumed["resumed_domains"] == ["a"]
    assert resumed["per_domain"]["a"] == first["per_domain"]["a"]
    assert resumed["per_domain"]["b"]["run_sha256"] == first["per_domain"]["b"]["run_sha256"]
    assert resumed["macro_ndcg_cut_10"] == first["macro_ndcg_cut_10"]
    checkpoint = json.loads((out / "report.json").read_text(encoding="utf-8"))
    checkpoint["per_domain"]["a"]["ndcg_cut_10"] = 0.25
    (out / "report.json").write_text(json.dumps(checkpoint), encoding="utf-8")
    repaired = run_release(data, out, "1a", "dev", resume=True)
    assert repaired["resumed_domains"] == ["b"]
    assert repaired["macro_ndcg_cut_10"] == first["macro_ndcg_cut_10"]
    with pytest.raises(ValueError, match="configuration or source"):
        run_release(data, out, "1a", "dev", top_k=20, resume=True)
    (data / "track1_tempo/a/qrels_dev.txt").write_text("q 0 d 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="configuration or source"):
        run_release(data, out, "1a", "dev", resume=True)
    assert not (out / ".evaluation.lock").exists()


def test_resume_refuses_concurrent_writer(tmp_path: Path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.json").write_text("{}", encoding="utf-8")
    (out / ".evaluation.lock").write_text("active", encoding="utf-8")
    with pytest.raises(FileExistsError):
        run_release(tmp_path / "data", out, "1a", "dev", resume=True)
    assert (out / ".evaluation.lock").read_text(encoding="utf-8") == "active"


@pytest.mark.parametrize("k", [1, 2, 3, 10, 100])
@pytest.mark.parametrize("question", ["history", "history government", "unmatched", "", "history history"])
def test_rank_shortlist_is_identical_to_canonical_search(tmp_path: Path, k: int, question: str):
    source = tmp_path / "corpus.jsonl"
    write_jsonl(
        source,
        [
            {"id": "a", "content": "history government"},
            {"id": "b", "content": "history government"},
            {"id": "z", "content": "history government"},
            {"id": "c", "content": "history history history war"},
            {"id": "d", "content": "government republic"},
        ],
    )
    with closing(sqlite3.connect(":memory:")) as conn:
        build_fts(conn, source, "id")
        assert search_rank(conn, question, k) == search(conn, question, k)
