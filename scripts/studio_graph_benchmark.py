"""Compare actual Studio retrieval graphs on pinned representative public DEV domains."""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from statistics import mean
from typing import Any

from huggingface_hub import snapshot_download
from reteco_validate import CASES, DATASET, compare, save

from rag_studio.application.official_scorer import parse_release
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.domain.step09 import ScorerDomain
from rag_studio.runtime import engine
from rag_studio.runtime.reteco_local import TRACKS, _file_hash, _id, _records, topics

REVISION = "c21e10ba8aa60eaa201f60fc4604364469c5ec17"
SCORER_COMMIT = "069fd1bc88ae5f480f5e9c82986803624f295438"
CANDIDATES = ("bm25", "rerank", "hybrid")
MAX_CORPUS_BYTES = 256 * 1024 * 1024


def graph(candidate: str) -> PipelineSpec:
    nodes: list[dict[str, Any]] = [
        {"id": "src", "type": "source.snapshot", "params": {}},
        {"id": "idx", "type": "index.bm25", "params": {"tokenizer": "char_bigram"}},
        {"id": "q", "type": "query.input", "params": {}},
        {"id": "bm", "type": "retrieve.bm25", "params": {"k": 100}},
    ]
    edges = [["src", "idx"], ["idx", "bm"], ["q", "bm"]]
    offline, online = ["src", "idx"], ["q", "bm"]
    if candidate == "rerank":
        nodes.append({"id": "rank", "type": "rerank.lexical", "params": {"top": 100, "tokenizer": "char_bigram"}})
        edges.extend([["bm", "rank"], ["q", "rank"]])
        online.append("rank")
    elif candidate == "hybrid":
        nodes.extend(
            [
                {"id": "si", "type": "index.sparse", "params": {"tokenizer": "char_bigram"}},
                {"id": "sp", "type": "retrieve.sparse", "params": {"k": 100}},
                {"id": "fuse", "type": "fuse.rrf", "params": {"top": 100, "k": 60}},
            ]
        )
        edges.extend([["src", "si"], ["si", "sp"], ["q", "sp"], ["bm", "fuse"], ["sp", "fuse"]])
        offline.append("si")
        online.extend(["sp", "fuse"])
    elif candidate != "bm25":
        raise ValueError("unknown candidate")
    return PipelineSpec.model_validate(
        {"nodes": nodes, "edges": edges, "lanes": {"offline": offline, "online": online}}
    )


def read_corpus(path: Path, id_key: str) -> list[engine.ChunkRecord]:
    if path.stat().st_size > MAX_CORPUS_BYTES:
        raise ValueError("representative in-memory corpus exceeds safety limit; no documents silently dropped")
    rows = []
    seen = set()
    for record in _records(path):
        doc_id = _id(record[id_key])
        if doc_id in seen or not isinstance(record["content"], str):
            raise ValueError("invalid or duplicate document")
        seen.add(doc_id)
        rows.append(engine.ChunkRecord(doc_id, record["content"]))
    if not rows:
        raise ValueError("empty corpus")
    return rows


def search_all(
    spec: PipelineSpec, art: engine.Artifacts, queries: list[tuple[str, str]], run_path: Path
) -> dict[str, dict[str, Any]]:
    """No qrels, gold, or relevance judgments enter retrieval."""
    traces: dict[str, dict[str, Any]] = {}
    with run_path.open("w", encoding="utf-8", newline="\n") as stream:
        for qid, question in queries:
            if qid in traces:
                raise ValueError("duplicate query")
            started = time.perf_counter()
            candidates, stages, _ = engine.run_online(spec, art, question)
            latency = (time.perf_counter() - started) * 1000
            ids = [c.chunk_id for c in candidates]
            if len(ids) > 100 or len(ids) != len(set(ids)) or any(cid not in art.corpus for cid in ids):
                raise ValueError("invalid graph results")
            # TREC ties must not reorder the actual Studio graph ranking.
            for rank, cid in enumerate(ids, 1):
                stream.write(f"{qid} Q0 {cid} {rank} {1 / rank:.17g} rs-graph\n")
            traces[qid] = {
                "latency_ms": latency,
                "final": ids,
                "stages": {stage.name: [c.chunk_id for c in stage.candidates] for stage in stages},
            }
    return traces


def score_run(
    qrels_path: Path, run_path: Path, domain: str, ids: list[str], traces: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    inp = ScorerDomain.model_construct(
        name=domain,
        qrels=qrels_path.read_text(encoding="utf-8"),
        run=run_path.read_text(encoding="utf-8"),
        corpus_ids="\n".join(sorted(ids)),
    )
    qrels, run, warnings = parse_release(inp)
    if not qrels or not set(qrels) <= traces.keys():
        raise ValueError("judged queries absent from input")
    scorer = importlib.import_module("pytrec_eval")
    scores = scorer.RelevanceEvaluator(qrels, {"ndcg_cut.10"}).evaluate(run) if run else {}
    details = {}
    for qid, judgments in qrels.items():
        trace = traces[qid]
        gold = [doc for doc, relevance in judgments.items() if relevance > 0]
        stages = trace["stages"]
        details[qid] = {
            "ndcg_at_10": float(scores.get(qid, {}).get("ndcg_cut_10", 0.0)),
            "latency_ms": trace["latency_ms"],
            "gold_ranks": {
                doc: {
                    stage: (ranked.index(doc) + 1 if doc in ranked else None) for stage, ranked in stages.items()
                }
                for doc in gold
            },
            "final_top10": trace["final"][:10],
            "gold_not_found_at_any_stage": [doc for doc in gold if not any(doc in ids for ids in stages.values())],
            "gold_missing_in_final_top10": [doc for doc in gold if doc not in trace["final"][:10]],
        }
    latencies = sorted(t["latency_ms"] for t in traces.values())
    row = {
        "documents": len(ids),
        "topics": len(qrels),
        "topics_with_results": len(run),
        "ndcg_cut_10": mean(d["ndcg_at_10"] for d in details.values()),
        "warnings": warnings,
        "p95_search_ms": latencies[max(0, math.ceil(len(latencies) * 0.95) - 1)],
        "run_sha256": _file_hash(run_path),
    }
    return {"per_domain": {domain: row}, "macro_ndcg_cut_10": row["ndcg_cut_10"]}, details


def paired(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    if not baseline or baseline.keys() != candidate.keys():
        raise ValueError("paired comparison requires identical judged queries")
    delta = {q: candidate[q]["ndcg_at_10"] - baseline[q]["ndcg_at_10"] for q in sorted(baseline)}
    return {
        "topics": len(delta),
        "delta_ndcg_at_10": mean(delta.values()),
        "improved": sum(x > 1e-12 for x in delta.values()),
        "worsened": sum(x < -1e-12 for x in delta.values()),
        "unchanged": sum(abs(x) <= 1e-12 for x in delta.values()),
        "per_query_delta": delta,
    }


def benchmark(data: Path, official: Path, out: Path) -> None:
    commit = subprocess.check_output(["git", "-C", str(official), "rev-parse", "HEAD"], text=True).strip()
    if commit != SCORER_COMMIT:
        raise ValueError("official scorer commit mismatch")
    out.mkdir(parents=True, exist_ok=False)
    snapshot_download(
        repo_id=DATASET,
        repo_type="dataset",
        revision=REVISION,
        local_dir=data,
        allow_patterns=["track1_tempo/iota/*", "track2_recor/drones/*"],
        token=False,
    )
    report: dict[str, Any] = {
        "status": "running",
        "dataset_revision": REVISION,
        "official_commit": commit,
        "official_scorer_sha256": _file_hash(official / "starter_kit/score_runs.py"),
        "graph_engine_sha256": _file_hash(Path(engine.__file__)),
        "python_version": sys.version,
        "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
        "candidate_specs": {name: graph(name).model_dump(mode="json") for name in CANDIDATES},
        "scope": "representative_public_dev_not_full_or_test",
        "cases": [],
    }
    summary = out / "summary.json"
    save(summary, report)
    try:
        for domain in dict.fromkeys(domain for _, _, domain in CASES):
            domain_cases = [(subtrack, history) for subtrack, history, d in CASES if d == domain]
            track, id_key, _, _ = TRACKS[domain_cases[0][0]]
            folder = data / track / domain
            corpus_path = folder / "documents.jsonl"
            corpus_hash = _file_hash(corpus_path)
            corpus = read_corpus(corpus_path, id_key)
            ids = [record.id for record in corpus]
            baseline: dict[str, dict[str, Any]] = {}
            art: engine.Artifacts | None = None
            for name in CANDIDATES:
                spec = graph(name)
                reused = art is not None and art.offline_hash == spec.config_hash("offline")
                started = time.perf_counter()
                if not reused:
                    art = None
                    art = engine.build_offline(spec, corpus)
                build_seconds = time.perf_counter() - started
                assert art is not None
                for subtrack, history in domain_cases:
                    case_track, _, task, qrels_key = TRACKS[subtrack]
                    if case_track != track:
                        raise ValueError("domain track mismatch")
                    ext = "json" if task == "benchmark" else "jsonl"
                    task_path, qrels_path = folder / f"{task}_dev.{ext}", folder / f"{qrels_key}_dev.txt"
                    hashes = {p.name: _file_hash(p) for p in (task_path, qrels_path)}
                    hashes[corpus_path.name] = corpus_hash
                    queries = list(topics(task_path, subtrack, history))
                    if not queries:
                        raise ValueError("empty task")
                    case = f"{subtrack}-{'history' if history else 'current'}"
                    root = out / case / name
                    dest = root / track / domain
                    dest.mkdir(parents=True)
                    run_path = dest / f"run_{subtrack}_dev.trec"
                    print(f"{case} {name}: {len(ids)} documents, {len(queries)} queries", flush=True)
                    traces = search_all(spec, art, queries, run_path)
                    local, details = score_run(qrels_path, run_path, domain, ids, traces)
                    cmd = [
                        sys.executable,
                        str(official / "starter_kit/score_runs.py"),
                        "--data",
                        str(data),
                        "--runs",
                        str(root),
                        "--subtrack",
                        subtrack,
                        "--split",
                        "dev",
                        "--domains",
                        domain,
                    ]
                    ref = json.loads(subprocess.check_output(cmd, text=True, encoding="utf-8"))
                    compare(local, ref)
                    if any(_file_hash(p) != hashes[p.name] for p in (corpus_path, task_path, qrels_path)):
                        raise ValueError("evaluation input changed")
                    save(root / "official.json", ref)
                    save(root / "query_diagnosis.json", details)
                    if name == "bm25":
                        baseline[case] = details
                    item = {
                        "case": case,
                        "candidate": name,
                        "domain": domain,
                        "config_hash": spec.config_hash(),
                        "input_sha256": hashes,
                        "shared_index_build_seconds": build_seconds,
                        "index_reused_from_prior_candidate": reused,
                        **local["per_domain"][domain],
                        "scorer_parity": True,
                        "paired_vs_bm25": paired(baseline[case], details),
                    }
                    report["cases"].append(item)
                    save(summary, report)
                    print(json.dumps({k: v for k, v in item.items() if k != "paired_vs_bm25"}), flush=True)
            del art
        if len(report["cases"]) != len(CASES) * len(CANDIDATES):
            raise ValueError("incomplete candidate coverage")
        report["status"] = "passed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(summary, report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--official", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    benchmark(args.data, args.official, args.out)


if __name__ == "__main__":
    main()
