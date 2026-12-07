"""Verify the full-coverage gate without downloading any public corpus."""

import hashlib
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from rag_studio.runtime.reteco_local import run_release


def dump(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_full_aggregation_requires_every_domain_and_intact_run(tmp_path: Path):
    entries = []
    artifacts = tmp_path / "artifacts"
    revision = "a" * 40
    commit = "b" * 40
    for track, count, cases in (
        ("track1_tempo", 13, ("1a-current", "1b-current")),
        ("track2_recor", 11, ("2a-current", "2a-history")),
    ):
        for i in range(count):
            domain = f"d{i}"
            entries.append({"track": track, "domain": domain})
            folder = artifacts / f"reteco-domain-{track}-{domain}"
            rows = []
            for case in cases:
                case_dir = folder / case
                subtrack = case.split("-")[0]
                run = case_dir / track / domain / f"run_{subtrack}_dev.trec"
                run.parent.mkdir(parents=True, exist_ok=True)
                run.write_bytes(b"q Q0 d 1 1 rs-fts5\n")
                sha = hashlib.sha256(run.read_bytes()).hexdigest()
                score = i / count
                detail = {
                    "documents": 1,
                    "topics": 1,
                    "topics_with_results": 1,
                    "ndcg_cut_10": score,
                    "run_sha256": sha,
                    "warnings": {},
                }
                local = {"status": "completed", "per_domain": {domain: detail}, "macro_ndcg_cut_10": score}
                dump(case_dir / "report.json", local)
                dump(case_dir / "official.json", local)
                rows.append(
                    {
                        "case": case,
                        "documents": 1,
                        "topics": 1,
                        "ndcg_at_10": score,
                        "run_sha256": sha,
                        "scorer_parity": True,
                    }
                )
            dump(
                folder / "summary.json",
                {
                    "status": "passed",
                    "track": track,
                    "domain": domain,
                    "revision": revision,
                    "official_commit": commit,
                    "official_scorer_sha256": "c" * 64,
                    "results": rows,
                },
            )
    plan = tmp_path / "plan.json"
    dump(plan, {"revision": revision, "official_commit": commit, "include": entries})
    out = tmp_path / "result.json"
    command = [
        sys.executable,
        "scripts/reteco_sharded.py",
        "aggregate",
        "--plan",
        str(plan),
        "--artifacts",
        str(artifacts),
        "--out",
        str(out),
    ]
    subprocess.run(command, check=True)
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["status"] == "passed"
    assert result["results"]["1a-current"]["macro_ndcg_at_10"] == pytest.approx(6 / 13)
    assert result["results"]["2a-history"]["domains"] == 11
    damaged = artifacts / "reteco-domain-track1_tempo-d0/1a-current/track1_tempo/d0/run_1a_dev.trec"
    damaged.write_bytes(b"corrupt")
    assert subprocess.run(command, check=False).returncode != 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["status"] == "incomplete"
    assert result["partial_scores"] is True
    assert result["results"]["1a-current"]["domains"] == 12
    assert result["missing_or_failed"][0]["domain"] == "d0"


def test_history_query_partitions_match_unsplit_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    recovery = importlib.import_module("reteco_history_recovery")
    monkeypatch.setattr(recovery, "download", lambda *args: None)
    data = tmp_path / "data"
    folder = data / "track1_tempo/history"
    folder.mkdir(parents=True)
    documents = [
        {"id": "a", "content": "history government"},
        {"id": "b", "content": "history government"},
        {"id": "z", "content": "science history"},
    ]
    queries = [
        {"id": "q1", "query": "history"},
        {"id": "q2", "query": "government"},
        {"id": "q3", "query": "unmatched"},
        {"id": "q4", "query": "science"},
    ]
    for filename, records in (("documents.jsonl", documents), ("examples_dev.jsonl", queries)):
        (folder / filename).write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    (folder / "qrels_dev.txt").write_text("q1 0 z 1\nq2 0 b 1\nq3 0 a 1\nq4 0 z 1\n", encoding="utf-8")
    direct = run_release(data, tmp_path / "direct", "1a", "dev")
    parts = tmp_path / "parts"
    for i in range(3):
        recovery.run_part(data, parts / f"history-1a-{i}", "1a", i, 3, "a" * 40)
    merged = recovery.merge_parts(data, parts, tmp_path / "merged", "1a", 3, "a" * 40)
    assert merged["macro_ndcg_cut_10"] == direct["macro_ndcg_cut_10"]
    assert merged["per_domain"]["history"]["run_sha256"] == direct["per_domain"]["history"]["run_sha256"]
    (parts / "history-1a-0/part.trec").write_text("corrupt", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid history partition"):
        recovery.merge_parts(data, parts, tmp_path / "damaged", "1a", 3, "a" * 40)
