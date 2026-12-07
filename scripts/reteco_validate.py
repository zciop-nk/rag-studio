"""공식 공개 dev 릴리스에서 실제 검색 후 별도 공식 score_runs.py와 비교."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

from huggingface_hub import HfApi, snapshot_download

from rag_studio.runtime.reteco_local import run_release

DATASET = "DataScience-UIBK/RETECO-SemEval2027"
CASES = (
    ("1a", False, "iota"),
    ("1b", False, "iota"),
    ("2a", False, "drones"),
    ("2a", True, "drones"),
)


def save(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def compare(local: dict[str, Any], official: dict[str, Any]) -> None:
    if set(local["per_domain"]) != set(official["per_domain"]):
        raise ValueError("domain universe differs")
    if not math.isclose(local["macro_ndcg_cut_10"], official["macro_ndcg_cut_10"], abs_tol=1e-12):
        raise ValueError("macro score differs")
    for domain, row in local["per_domain"].items():
        ref = official["per_domain"][domain]
        if (
            row["topics"] != ref["topics"]
            or row["topics_with_results"] != ref["topics_with_results"]
            or not math.isclose(row["ndcg_cut_10"], ref["ndcg_cut_10"], abs_tol=1e-12)
            or any(n != ref[key] for key, n in row["warnings"].items())
        ):
            raise ValueError(f"domain scorer mismatch: {domain}")


def validate(
    scope: str, data: Path, official: Path, out: Path, cache: Path | None = None, workers: int = 1
) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {"status": "running", "scope": scope, "results": []}
    target = out / "summary.json"
    save(target, report)
    try:
        info = HfApi().dataset_info(DATASET, token=False)
        if not info.sha:
            raise ValueError("dataset revision is not resolved")
        report["dataset_revision"] = info.sha
        report["official_commit"] = subprocess.check_output(
            ["git", "-C", str(official), "rev-parse", "HEAD"], text=True
        ).strip()
        patterns = (
            ["track1_tempo/iota/*", "track2_recor/drones/*"]
            if scope == "representative"
            else ["track1_tempo/*/*", "track2_recor/*/*"]
        )
        snapshot_download(
            repo_id=DATASET,
            repo_type="dataset",
            revision=info.sha,
            local_dir=data,
            allow_patterns=patterns,
            token=False,
        )
        if scope == "full":
            for track, count in (("track1_tempo", 13), ("track2_recor", 11)):
                if sum(p.is_dir() for p in (data / track).iterdir()) != count:
                    raise ValueError(f"unexpected full release domain count: {track}")
        for subtrack, history, domain in CASES:
            run_dir = out / f"{subtrack}-{'history' if history else 'current'}"
            domains = [domain] if scope == "representative" else None
            local = run_release(
                data, run_dir, subtrack, "dev", domains=domains, history=history, cache=cache, workers=workers
            )
            cmd = [
                sys.executable,
                str(official / "starter_kit/score_runs.py"),
                "--data",
                str(data),
                "--runs",
                str(run_dir),
                "--subtrack",
                subtrack,
                "--split",
                "dev",
            ]
            if domains:
                cmd += ["--domains", *domains]
            raw = subprocess.check_output(cmd, text=True, encoding="utf-8")
            ref = json.loads(raw)
            save(run_dir / "official.json", ref)
            compare(local, ref)
            result = {
                "subtrack": subtrack,
                "history": history,
                "domains": len(local["per_domain"]),
                "documents": sum(d["documents"] for d in local["per_domain"].values()),
                "topics": sum(d["topics"] for d in local["per_domain"].values()),
                "ndcg_at_10": local["macro_ndcg_cut_10"],
                "scorer_parity": True,
                "index_reused": sum(d["index_reused"] for d in local["per_domain"].values()),
                "index_seconds": sum(d["index_seconds"] for d in local["per_domain"].values()),
                "search_seconds": sum(d["search_seconds"] for d in local["per_domain"].values()),
            }
            report["results"].append(result)
            print(json.dumps(result), flush=True)
            save(target, report)
        report["status"] = "passed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(target, report)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scope", choices=("representative", "full"), default="representative")
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--official", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cache", type=Path, help="trusted local persistent index directory")
    ap.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = ap.parse_args()
    validate(args.scope, args.data, args.official, args.out, args.cache, args.workers)


if __name__ == "__main__":
    main()
