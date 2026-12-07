"""Verify the full-coverage gate without downloading any public corpus."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest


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
