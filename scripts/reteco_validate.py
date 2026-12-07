"""공식 공개 dev 릴리스에서 실제 검색 후 별도 공식 score_runs.py와 비교."""

from __future__ import annotations

import argparse
import hashlib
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
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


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
    scope: str,
    data: Path,
    official: Path,
    out: Path,
    cache: Path | None = None,
    workers: int = 1,
    *,
    revision: str | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    if resume:
        if not (out / "summary.json").is_file():
            raise ValueError("resume requires summary.json")
    else:
        out.mkdir(parents=True, exist_ok=False)
    lock_path = out / ".validation.lock"
    with lock_path.open("x", encoding="utf-8") as lock:
        lock.write("active validation; remove only after confirming process stopped")
    try:
        return _validate(scope, data, official, out, cache, workers, revision=revision, resume=resume)
    finally:
        lock_path.unlink()


def _validate(
    scope: str,
    data: Path,
    official: Path,
    out: Path,
    cache: Path | None,
    workers: int,
    *,
    revision: str | None,
    resume: bool,
) -> dict[str, Any]:
    target = out / "summary.json"
    prior = json.loads(target.read_text(encoding="utf-8")) if resume else {}
    resolved = revision or prior.get("dataset_revision") or HfApi().dataset_info(DATASET, token=False).sha
    if not isinstance(resolved, str) or len(resolved) != 40 or any(c not in "0123456789abcdef" for c in resolved):
        raise ValueError("dataset revision must be an exact commit SHA")
    official_commit = subprocess.check_output(["git", "-C", str(official), "rev-parse", "HEAD"], text=True).strip()
    scorer_path = official / "starter_kit/score_runs.py"
    with scorer_path.open("rb") as stream:
        scorer_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    identity = {
        "scope": scope,
        "dataset_revision": resolved,
        "official_commit": official_commit,
        "official_scorer_sha256": scorer_sha,
    }
    if resume and any(prior.get(key) != value for key, value in identity.items()):
        raise ValueError("resume scope or revision changed")
    report: dict[str, Any] = {"status": "running", **identity, "results": []}
    save(target, report)
    try:
        data = data / resolved
        patterns = (
            ["track1_tempo/iota/*", "track2_recor/drones/*"]
            if scope == "representative"
            else ["track1_tempo/*/*", "track2_recor/*/*"]
        )
        snapshot_download(
            repo_id=DATASET,
            repo_type="dataset",
            revision=resolved,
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
                data,
                run_dir,
                subtrack,
                "dev",
                domains=domains,
                history=history,
                cache=cache,
                workers=workers,
                resume=resume and run_dir.exists(),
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
                "resumed_domains": len(local["resumed_domains"]),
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
    ap.add_argument("--scope", choices=("fast", "representative", "standard", "full"), default="representative")
    ap.add_argument("--data", type=Path)
    ap.add_argument("--official", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cache", type=Path, help="trusted local persistent index directory")
    ap.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    ap.add_argument("--revision", help="exact public dataset commit SHA")
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    if args.scope == "fast":
        if args.resume:
            ap.error("fast mode does not use checkpoints")
        args.out.mkdir(parents=True, exist_ok=False)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/backend/unit/test_reteco_local.py",
                "tests/backend/unit/test_reasoning.py",
                "-q",
            ],
            check=False,
        )
        save(args.out / "summary.json", {"scope": "fast", "exit_code": result.returncode})
        raise SystemExit(result.returncode)
    if args.data is None or args.official is None:
        ap.error("--data and --official are required for public data evaluation")
    scope = "representative" if args.scope == "standard" else args.scope
    validate(
        scope,
        args.data,
        args.official,
        args.out,
        args.cache,
        args.workers,
        revision=args.revision,
        resume=args.resume,
    )


if __name__ == "__main__":
    main()
