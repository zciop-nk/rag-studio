"""Recover the slow history domain by query partitions, keeping full-corpus BM25."""

from __future__ import annotations

import argparse
import importlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from statistics import mean
from typing import Any

from huggingface_hub import snapshot_download
from reteco_validate import DATASET, compare, save

from rag_studio.application.official_scorer import parse_release
from rag_studio.domain.step09 import ScorerDomain
from rag_studio.runtime.reteco_local import (
    _file_hash,
    _id,
    _records,
    open_index,
    search,
    search_rank,
    topics,
)

TRACK = "track1_tempo"
DOMAIN = "history"
CASES = ("1a", "1b")


def paths(data: Path, case: str) -> tuple[Path, Path, Path]:
    folder = data / TRACK / DOMAIN
    task = "examples" if case == "1a" else "steps"
    qrels = "qrels" if case == "1a" else "qrels_steps"
    return folder / "documents.jsonl", folder / f"{task}_dev.jsonl", folder / f"{qrels}_dev.txt"


def download(data: Path, revision: str) -> None:
    snapshot_download(
        repo_id=DATASET,
        repo_type="dataset",
        revision=revision,
        local_dir=data,
        allow_patterns=[f"{TRACK}/{DOMAIN}/documents.jsonl", f"{TRACK}/{DOMAIN}/*dev*"],
        token=False,
    )


def partition(queries: list[tuple[str, str]], part: int, count: int) -> list[tuple[str, str]]:
    if not 1 <= count <= 32 or not 0 <= part < count:
        raise ValueError("invalid partition")
    return queries[len(queries) * part // count : len(queries) * (part + 1) // count]


def load_queries(task: Path, case: str) -> list[tuple[str, str]]:
    queries = list(topics(task, case, False))
    if len({q for q, _ in queries}) != len(queries):
        raise ValueError("duplicate topic")
    return queries


def input_hashes(files: tuple[Path, Path, Path]) -> dict[str, str]:
    return {p.name: _file_hash(p) for p in files}


def run_part(data: Path, out: Path, case: str, part: int, count: int, revision: str) -> None:
    out.mkdir(parents=True, exist_ok=False)
    download(data, revision)
    files = paths(data, case)
    corpus, task, _ = files
    hashes = input_hashes(files)
    queries = partition(load_queries(task, case), part, count)
    run = out / "part.trec"
    started = time.perf_counter()
    print(f"{case} part {part}/{count}: building full corpus index; {len(queries)} queries", flush=True)
    with open_index(corpus, "id", hashes[corpus.name], None, out) as (conn, ids, _):
        print(f"index ready: {len(ids)} documents", flush=True)
        last = time.perf_counter()
        active = ""

        def heartbeat() -> int:
            nonlocal last
            now = time.perf_counter()
            if now - last >= 30:
                print(f"searching {active}; {now - started:.1f}s elapsed", flush=True)
                last = now
            return 0

        conn.set_progress_handler(heartbeat, 10000)
        with run.open("w", encoding="utf-8", newline="\n") as stream:
            for i, (qid, query) in enumerate(queries, 1):
                active = qid
                print(f"topic {i}/{len(queries)}: {qid}", flush=True)
                for rank, (doc, score) in enumerate(search_rank(conn, query, 100), 1):
                    stream.write(f"{qid} Q0 {doc} {rank} {score:.17g} rs-fts5\n")
    if input_hashes(files) != hashes:
        raise ValueError("inputs changed")
    save(
        out / "manifest.json",
        {
            "revision": revision,
            "case": case,
            "part": part,
            "count": count,
            "queries": [qid for qid, _ in queries],
            "documents": len(ids),
            "input_sha256": hashes,
            "run_sha256": _file_hash(run),
            "seconds": time.perf_counter() - started,
        },
    )


def merge_parts(data: Path, parts: Path, out: Path, case: str, count: int, revision: str) -> dict[str, Any]:
    files = paths(data, case)
    corpus, task, qrels_file = files
    hashes = input_hashes(files)
    queries = load_queries(task, case)
    ids = {_id(record["id"]) for record in _records(corpus)}
    if not ids:
        raise ValueError("empty corpus")
    target = out / TRACK / DOMAIN
    target.mkdir(parents=True, exist_ok=False)
    run = target / f"run_{case}_dev.trec"
    with run.open("w", encoding="utf-8", newline="\n") as stream:
        for part in range(count):
            folder = parts / f"history-{case}-{part}"
            meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            expected = [qid for qid, _ in partition(queries, part, count)]
            part_run = folder / "part.trec"
            if (
                meta["revision"] != revision
                or meta["case"] != case
                or meta["part"] != part
                or meta["count"] != count
                or meta["queries"] != expected
                or meta["documents"] != len(ids)
                or meta["input_sha256"] != hashes
                or meta["run_sha256"] != _file_hash(part_run)
            ):
                raise ValueError(f"invalid history partition: {case}/{part}")
            expected_set = set(expected)
            with part_run.open(encoding="utf-8") as source:
                for line in source:
                    fields = line.split()
                    if (
                        len(fields) != 6
                        or fields[0] not in expected_set
                        or fields[2] not in ids
                        or not math.isfinite(float(fields[4]))
                    ):
                        raise ValueError("invalid partition run row")
                    stream.write(line)
    inp = ScorerDomain.model_construct(
        name=DOMAIN,
        qrels=qrels_file.read_text(encoding="utf-8"),
        run=run.read_text(encoding="utf-8"),
        corpus_ids="\n".join(sorted(ids)),
    )
    qrels, retrieved, warnings = parse_release(inp)
    if not set(qrels) <= {q for q, _ in queries}:
        raise ValueError("missing judged query")
    scorer = importlib.import_module("pytrec_eval")
    evaluated = scorer.RelevanceEvaluator(qrels, {"ndcg_cut.10"}).evaluate(retrieved) if retrieved else {}
    score = mean(float(evaluated.get(q, {}).get("ndcg_cut_10", 0.0)) for q in qrels)
    detail = {
        "documents": len(ids),
        "topics": len(qrels),
        "topics_with_results": len(retrieved),
        "ndcg_cut_10": score,
        "warnings": warnings,
        "input_sha256": hashes,
        "run_sha256": _file_hash(run),
    }
    if input_hashes(files) != hashes:
        raise ValueError("inputs changed")
    local = {"status": "completed", "per_domain": {DOMAIN: detail}, "macro_ndcg_cut_10": score}
    save(out / "report.json", local)
    return local


def recover(data: Path, parts: Path, out: Path, official: Path, count: int, revision: str) -> None:
    out.mkdir(parents=True, exist_ok=False)
    download(data, revision)
    scorer = official / "starter_kit/score_runs.py"
    commit = subprocess.check_output(["git", "-C", str(official), "rev-parse", "HEAD"], text=True).strip()
    rows = []
    for case in CASES:
        case_dir = out / f"{case}-current"
        local = merge_parts(data, parts, case_dir, case, count, revision)
        cmd = [
            sys.executable,
            str(scorer),
            "--data",
            str(data),
            "--runs",
            str(case_dir),
            "--subtrack",
            case,
            "--split",
            "dev",
            "--domains",
            DOMAIN,
        ]
        ref = json.loads(subprocess.check_output(cmd, text=True, encoding="utf-8"))
        save(case_dir / "official.json", ref)
        compare(local, ref)
        detail = local["per_domain"][DOMAIN]
        rows.append(
            {
                "case": f"{case}-current",
                "documents": detail["documents"],
                "topics": detail["topics"],
                "ndcg_at_10": detail["ndcg_cut_10"],
                "run_sha256": detail["run_sha256"],
                "scorer_parity": True,
                "query_partitions": count,
            }
        )
    save(
        out / "summary.json",
        {
            "status": "passed",
            "track": TRACK,
            "domain": DOMAIN,
            "revision": revision,
            "official_commit": commit,
            "official_scorer_sha256": _file_hash(scorer),
            "results": rows,
        },
    )


def verify_public_rank(data: Path, revision: str) -> None:
    snapshot_download(
        repo_id=DATASET,
        repo_type="dataset",
        revision=revision,
        local_dir=data,
        allow_patterns=["track1_tempo/iota/documents.jsonl", "track1_tempo/iota/*dev*"],
        token=False,
    )
    folder = data / TRACK / "iota"
    corpus = folder / "documents.jsonl"
    with open_index(corpus, "id", _file_hash(corpus), None, data) as (conn, ids, _):
        count = 0
        for case, filename in (("1a", "examples_dev.jsonl"), ("1b", "steps_dev.jsonl")):
            for qid, query in load_queries(folder / filename, case):
                if search_rank(conn, query, 100) != search(conn, query, 100):
                    raise ValueError(f"rank search differs from original: {case}/{qid}")
                count += 1
        if count == 0:
            raise ValueError("no public rank parity queries")
        print(f"PUBLIC_RANK_PARITY PASS: {count} queries, {len(ids)} documents", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("parity")
    v.add_argument("--data", type=Path, required=True)
    v.add_argument("--revision", required=True)
    p = sub.add_parser("part")
    p.add_argument("--case", choices=CASES, required=True)
    p.add_argument("--part", type=int, required=True)
    m = sub.add_parser("merge")
    m.add_argument("--parts", type=Path, required=True)
    m.add_argument("--official", type=Path, required=True)
    for child in (p, m):
        child.add_argument("--data", type=Path, required=True)
        child.add_argument("--out", type=Path, required=True)
        child.add_argument("--count", type=int, required=True)
        child.add_argument("--revision", required=True)
    args = parser.parse_args()
    if args.command == "parity":
        verify_public_rank(args.data, args.revision)
    elif args.command == "part":
        run_part(args.data, args.out, args.case, args.part, args.count, args.revision)
    else:
        recover(args.data, args.parts, args.out, args.official, args.count, args.revision)


if __name__ == "__main__":
    main()
