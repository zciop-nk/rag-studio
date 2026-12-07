"""로컬 RETECO 릴리스용 디스크 기반 FTS5 검색 기준선.

Studio UI와 공식 Lucene baseline의 대체물이 아니다. 원본 문서 ID로 검색하고
주최 측 run 처리 규칙과 pytrec_eval nDCG@10을 적용한다. 네트워크 호출 없음.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import math
import re
import sqlite3
import sys
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing, contextmanager
from pathlib import Path
from statistics import mean
from threading import Lock
from typing import Any

from ..application.official_scorer import parse_release
from ..domain.step09 import ScorerDomain

TRACKS = {
    "1a": ("track1_tempo", "id", "examples", "qrels"),
    "1b": ("track1_tempo", "id", "steps", "qrels_steps"),
    "2a": ("track2_recor", "doc_id", "benchmark", "qrels"),
    "2c": ("track2_recor", "doc_id", "benchmark", "qrels"),
}
MAX_QUERY_TERMS = 256
INDEX_SCHEMA = 1


def _records(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError(f"JSONL object required: {path}")
                yield record


def _file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _id(value: Any) -> str:
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ValueError("TREC ID must be a non-empty string without whitespace")
    return value


def topics(path: Path, subtrack: str, history: bool) -> Iterator[tuple[str, str]]:
    if subtrack == "1a":
        for record in _records(path):
            yield _id(record["id"]), str(record["query"])
    elif subtrack == "1b":
        for record in _records(path):
            for step in record["steps"]:
                yield _id(step["step_id"]), f"{record['query']}\n\nStep: {step['step_instruction']}"
    else:
        for conv in json.loads(path.read_text(encoding="utf-8")):
            for turn in conv["turns"]:
                query = str(turn["query"])
                prior = turn.get("conversation_history", "")
                if history and prior and prior != "No previous conversation.":
                    query += f"\n\nConversation History:\n{prior}"
                yield _id(f"{conv['id']}_turn_{turn['turn_id']}"), query


def build_fts(conn: sqlite3.Connection, source: Path, id_key: str) -> set[str]:
    conn.execute("CREATE VIRTUAL TABLE docs USING fts5(doc_id UNINDEXED, content, tokenize='porter unicode61')")
    ids: set[str] = set()

    def rows() -> Iterator[tuple[str, str]]:
        for record in _records(source):
            doc_id = _id(record[id_key])
            if doc_id in ids or not isinstance(record["content"], str):
                raise ValueError("duplicate document ID or non-string content")
            ids.add(doc_id)
            yield doc_id, record["content"]

    with conn:
        conn.executemany("INSERT INTO docs(doc_id, content) VALUES (?, ?)", rows())
    if not ids:
        raise ValueError("empty corpus")
    return ids


def search(conn: sqlite3.Connection, question: str, k: int) -> list[tuple[str, float]]:
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", question.casefold())))[:MAX_QUERY_TERMS]
    if not words:
        return []
    match = " OR ".join(f'"{word}"' for word in words)
    return [
        (str(doc), -float(cost))
        for doc, cost in conn.execute(
            "SELECT doc_id, bm25(docs) AS cost FROM docs WHERE docs MATCH ? ORDER BY cost, doc_id DESC LIMIT ?",
            (match, k),
        )
    ]


def search_rank(conn: sqlite3.Connection, question: str, k: int) -> list[tuple[str, float]]:
    """FTS5 rank top-k plus exact doc-id tie handling; avoid reading every matched document."""
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", question.casefold())))[:MAX_QUERY_TERMS]
    if not words:
        return []
    match = " OR ".join(f'"{word}"' for word in words)
    ranked = conn.execute(
        "SELECT rowid, rank FROM docs WHERE docs MATCH ? ORDER BY rank LIMIT ?", (match, k + 1)
    ).fetchall()
    if len(ranked) > k and ranked[k - 1][1] == ranked[k][1]:
        return search(conn, question, k)
    hits = []
    for rowid, cost in ranked[:k]:
        doc = conn.execute("SELECT doc_id FROM docs WHERE rowid = ?", (rowid,)).fetchone()
        if doc is None:
            raise ValueError("rank returned a missing row")
        hits.append((str(doc[0]), -float(cost)))
    hits.sort(key=lambda hit: hit[0], reverse=True)
    hits.sort(key=lambda hit: hit[1], reverse=True)
    return hits


def _checkpoint_hash(row: dict[str, Any]) -> str:
    payload = {k: v for k, v in row.items() if k != "checkpoint_sha256"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


@contextmanager
def open_index(
    corpus: Path, id_key: str, corpus_hash: str, cache: Path | None, scratch: Path
) -> Iterator[tuple[sqlite3.Connection, set[str], bool]]:
    """캐시는 신뢰하는 로컬 폴더에만 저장한다. 내용·SQLite 버전 변경 시 새 색인."""
    if cache is None:
        with (
            tempfile.TemporaryDirectory(prefix="rs-reteco-", dir=scratch) as tmp,
            closing(sqlite3.connect(Path(tmp) / "corpus.db")) as conn,
        ):
            ids = build_fts(conn, corpus, id_key)
            if _file_hash(corpus) != corpus_hash:
                raise ValueError("corpus changed during indexing")
            yield conn, ids, False
        return

    cache.mkdir(parents=True, exist_ok=True)
    identity = f"{INDEX_SCHEMA}:{sqlite3.sqlite_version}:{id_key}:{corpus_hash}"
    key = hashlib.sha256(identity.encode()).hexdigest()
    entry = cache / key
    db = entry / "corpus.db"
    manifest = entry / "manifest.json"
    reused = entry.exists()
    if not reused:
        with tempfile.TemporaryDirectory(prefix=".build-", dir=cache) as tmp:
            stage = Path(tmp) / "entry"
            stage.mkdir()
            staged_db = stage / "corpus.db"
            with closing(sqlite3.connect(staged_db)) as conn:
                ids = build_fts(conn, corpus, id_key)
                if _file_hash(corpus) != corpus_hash:
                    raise ValueError("corpus changed during indexing")
            _write_json(
                stage / "manifest.json",
                {"identity": identity, "documents": len(ids), "database_sha256": _file_hash(staged_db)},
            )
            try:
                stage.rename(entry)
            except OSError:
                # 다른 실행이 완성된 동일 키를 먼저 게시했으면 그 결과만 검증한다.
                if not entry.is_dir():
                    raise
                reused = True

    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if meta["identity"] != identity or meta["database_sha256"] != _file_hash(db):
        raise ValueError(f"invalid index cache entry: {entry}; remove and rebuild")
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        ids = {str(row[0]) for row in conn.execute("SELECT doc_id FROM docs")}
        if len(ids) != meta["documents"]:
            raise ValueError("index cache document count mismatch")
        yield conn, ids, reused


def run_release(
    data: Path,
    out: Path,
    subtrack: str,
    split: str,
    *,
    domains: list[str] | None = None,
    history: bool = False,
    top_k: int = 100,
    cache: Path | None = None,
    workers: int = 1,
    resume: bool = False,
) -> dict[str, Any]:
    if resume:
        if not (out / "report.json").is_file():
            raise ValueError("resume requires an existing report")
    else:
        out.mkdir(parents=True, exist_ok=False)
    lock_path = out / ".evaluation.lock"
    with lock_path.open("x", encoding="utf-8") as lock:
        lock.write("active evaluation; remove only after confirming the process has stopped")
    try:
        return _run_release(
            data,
            out,
            subtrack,
            split,
            domains=domains,
            history=history,
            top_k=top_k,
            cache=cache,
            workers=workers,
            resume=resume,
        )
    finally:
        lock_path.unlink()


def _run_release(
    data: Path,
    out: Path,
    subtrack: str,
    split: str,
    *,
    domains: list[str] | None = None,
    history: bool = False,
    top_k: int = 100,
    cache: Path | None = None,
    workers: int = 1,
    resume: bool = False,
) -> dict[str, Any]:
    if subtrack not in TRACKS or split not in ("train", "dev") or not 10 <= top_k <= 1000:
        raise ValueError("invalid subtrack, split or top_k")
    if not 1 <= workers <= 4:
        raise ValueError("workers must be between 1 and 4")
    if history and subtrack not in ("2a", "2c"):
        raise ValueError("history only applies to conversation retrieval")
    track, id_key, task, qrels_key = TRACKS[subtrack]
    root = data / track
    available = sorted(p.name for p in root.iterdir() if p.is_dir())
    selected = sorted(domains) if domains is not None else available
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(available):
        raise ValueError("domains must be unique and present in the release")
    scorer = importlib.import_module("pytrec_eval")
    scorer_lock = Lock()
    report: dict[str, Any] = {
        "status": "running",
        "checkpoint_schema": 2,
        "retrieval_code_sha256": _file_hash(Path(__file__)),
        "scoring_code_sha256": _file_hash(Path(__file__).parent.parent / "application" / "official_scorer.py"),
        "index_schema": INDEX_SCHEMA,
        "scorer_version": importlib.metadata.version("pytrec-eval-terrier"),
        "scope": "local_release_files",
        "retriever": "sqlite_fts5_porter_unicode61",
        "official_baseline": False,
        "organizer_verified": False,
        "subtrack": subtrack,
        "split": split,
        "history": history,
        "top_k": top_k,
        "max_query_terms": MAX_QUERY_TERMS,
        "sqlite_version": sqlite3.sqlite_version,
        "partial_domains": domains is not None,
        "domain_coverage_verified": False,
        "index_cache_enabled": cache is not None,
        "workers": workers,
        "selected_domains": selected,
        "available_domains": available,
        "per_domain": {},
    }

    def inputs(domain: str) -> tuple[Path, Path, Path]:
        folder = root / domain
        return (
            folder / "documents.jsonl",
            folder / f"{task}_{split}.{'json' if task == 'benchmark' else 'jsonl'}",
            folder / f"{qrels_key}_{split}.txt",
        )

    input_hashes = {d: {p.name: _file_hash(p) for p in inputs(d)} for d in selected}
    report["input_sha256"] = input_hashes
    report_path = out / "report.json"
    if resume:
        prior = json.loads(report_path.read_text(encoding="utf-8"))
        mutable = {"status", "per_domain", "workers", "index_cache_enabled"}
        if any(prior.get(key) != value for key, value in report.items() if key not in mutable):
            raise ValueError("resume configuration or source files changed; use a new output directory")
        for domain, row in prior["per_domain"].items():
            if domain not in selected or row.get("input_sha256") != input_hashes[domain]:
                raise ValueError("invalid checkpoint domain or input digest")
            path = out / track / domain / f"run_{subtrack}_{split}.trec"
            score = row.get("ndcg_cut_10")
            if (
                path.is_file()
                and _file_hash(path) == row.get("run_sha256")
                and row.get("checkpoint_sha256") == _checkpoint_hash(row)
                and isinstance(score, (int, float))
                and math.isfinite(score)
                and 0 <= score <= 1
            ):
                report["per_domain"][domain] = row
    report["resumed_domains"] = sorted(report["per_domain"])
    report["domain_errors"] = {}
    _write_json(report_path, report)

    def evaluate_domain(domain: str) -> dict[str, Any]:
        started = time.perf_counter()
        corpus, task_file, qrels_file = inputs(domain)
        hashes = input_hashes[domain]
        target = out / track / domain
        target.mkdir(parents=True, exist_ok=resume)
        final_path = target / f"run_{subtrack}_{split}.trec"
        run_path = final_path.with_suffix(".tmp")
        seen: set[str] = set()
        print(f"[{domain}] index preparation started", file=sys.stderr, flush=True)
        index_started = time.perf_counter()
        with open_index(corpus, id_key, hashes[corpus.name], cache, out) as (conn, ids, reused):
            index_seconds = time.perf_counter() - index_started
            print(f"[{domain}] index ready; reused={reused}; documents={len(ids)}", file=sys.stderr, flush=True)
            search_started = time.perf_counter()
            last_progress = search_started
            active_qid = ""

            def heartbeat() -> int:
                nonlocal last_progress
                now = time.perf_counter()
                if now - last_progress >= 30:
                    print(f"[{domain}] searching topic {active_qid}; started={len(seen)}", file=sys.stderr, flush=True)
                    last_progress = now
                return 0

            conn.set_progress_handler(heartbeat, 10000)
            with run_path.open("w", encoding="utf-8", newline="\n") as stream:
                for qid, question in topics(task_file, subtrack, history):
                    if qid in seen:
                        raise ValueError(f"duplicate topic: {qid}")
                    seen.add(qid)
                    active_qid = qid
                    if len(seen) == 1 or len(seen) % 10 == 0:
                        print(f"[{domain}] starting topic {len(seen)}: {qid}", file=sys.stderr, flush=True)
                    for rank, (doc, score) in enumerate(search(conn, question, top_k), 1):
                        stream.write(f"{qid} Q0 {doc} {rank} {score:.17g} rs-fts5\n")
        print(f"[{domain}] search complete; topics={len(seen)}; scoring", file=sys.stderr, flush=True)
        search_seconds = time.perf_counter() - search_started
        if any(_file_hash(p) != hashes[p.name] for p in (corpus, task_file, qrels_file)):
            raise ValueError("input changed during evaluation")
        # 로컬 도메인별 평가이며 웹 입력 크기 제한을 우회하는 API가 아니다.
        inp = ScorerDomain.model_construct(
            name=domain,
            qrels=qrels_file.read_text(encoding="utf-8"),
            run=run_path.read_text(encoding="utf-8"),
            corpus_ids="\n".join(sorted(ids)),
        )
        qrels, run, warnings = parse_release(inp)
        if not set(qrels) <= seen:
            raise ValueError("qrels contains topics absent from the task file")
        with scorer_lock:
            evaluated = scorer.RelevanceEvaluator(qrels, {"ndcg_cut.10"}).evaluate(run) if run else {}
        score_value = mean(float(evaluated.get(qid, {}).get("ndcg_cut_10", 0.0)) for qid in qrels)
        run_path.replace(final_path)
        row: dict[str, Any] = {
            "documents": len(ids),
            "index_reused": reused,
            "index_seconds": round(index_seconds, 3),
            "search_seconds": round(search_seconds, 3),
            "topics": len(qrels),
            "topics_with_results": len(run),
            "ndcg_cut_10": score_value,
            "warnings": warnings,
            "input_sha256": hashes,
            "run_sha256": _file_hash(final_path),
            "seconds": round(time.perf_counter() - started, 3),
        }
        row["checkpoint_sha256"] = _checkpoint_hash(row)
        return row

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = {
                pool.submit(evaluate_domain, domain): domain
                for domain in selected
                if domain not in report["per_domain"]
            }
            for future in as_completed(pending):
                domain = pending[future]
                try:
                    report["per_domain"][domain] = future.result()
                except Exception as exc:
                    report["domain_errors"][domain] = f"{type(exc).__name__}: {exc}"
                _write_json(report_path, report)
                print(f"completed {len(report['per_domain'])}/{len(selected)}: {domain}", file=sys.stderr, flush=True)
        if report["domain_errors"]:
            raise ValueError(f"domain evaluation failed: {report['domain_errors']}")
        report["per_domain"] = {d: report["per_domain"][d] for d in selected}
        report["macro_ndcg_cut_10"] = mean(d["ndcg_cut_10"] for d in report["per_domain"].values())
        report["status"] = "completed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        _write_json(report_path, report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new output folder, or existing with --resume")
    parser.add_argument("--subtrack", choices=sorted(TRACKS), required=True)
    parser.add_argument("--split", choices=("train", "dev"), default="dev")
    parser.add_argument("--domains", nargs="+")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--top-k", type=int, default=100)
    parser.add_argument("--cache", type=Path, help="trusted local persistent index directory")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    report = run_release(
        args.data,
        args.out,
        args.subtrack,
        args.split,
        domains=args.domains,
        history=args.history,
        top_k=args.top_k,
        cache=args.cache,
        workers=args.workers,
        resume=args.resume,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
