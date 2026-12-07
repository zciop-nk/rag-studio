"""Run one public RETECO domain per isolated CI job and verify complete aggregation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from statistics import mean
from typing import Any

from huggingface_hub import HfApi, snapshot_download
from reteco_validate import DATASET, compare, save

from rag_studio.runtime.reteco_local import run_release

TRACK_COUNTS = {"track1_tempo": 13, "track2_recor": 11}
CASES = {
    "track1_tempo": (("1a", False), ("1b", False)),
    "track2_recor": (("2a", False), ("2a", True)),
}
OFFICIAL = "https://github.com/DataScienceUIBK/RETECO.git"


def plan(out: Path, github_output: Path | None = None) -> None:
    api = HfApi()
    revision = api.dataset_info(DATASET, token=False).sha
    if not revision or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("unresolved data revision")
    commit = subprocess.check_output(["git", "ls-remote", OFFICIAL, "HEAD"], text=True).split()[0]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("unresolved scorer commit")
    files = api.list_repo_files(DATASET, repo_type="dataset", revision=revision, token=False)
    rows = []
    for track, count in TRACK_COUNTS.items():
        names = sorted(
            {
                path.split("/")[1]
                for path in files
                if re.fullmatch(rf"{track}/[a-zA-Z0-9_.-]+/documents\.jsonl", path)
            }
        )
        if len(names) != count or any(d in (".", "..") for d in names):
            raise ValueError(f"unexpected domain inventory: {track} {names}")
        rows.extend({"track": track, "domain": d} for d in names)
    payload = {"revision": revision, "official_commit": commit, "include": rows}
    out.parent.mkdir(parents=True, exist_ok=True)
    save(out, payload)
    if github_output:
        with github_output.open("a", encoding="utf-8") as stream:
            stream.write(f"matrix={json.dumps({'include': rows}, separators=(',', ':'))}\n")
            stream.write(f"revision={revision}\nscorer_commit={commit}\n")
    print(json.dumps(payload), flush=True)


def run_domain(
    track: str, domain: str, revision: str, official: Path, data: Path, out: Path, cache: Path
) -> None:
    if track not in CASES or not re.fullmatch(r"[a-zA-Z0-9_.-]+", domain) or domain in (".", ".."):
        raise ValueError("invalid domain")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid release revision")
    out.mkdir(parents=True, exist_ok=False)
    commit = subprocess.check_output(["git", "-C", str(official), "rev-parse", "HEAD"], text=True).strip()
    scorer = official / "starter_kit/score_runs.py"
    with scorer.open("rb") as stream:
        scorer_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    report: dict[str, Any] = {
        "status": "running",
        "track": track,
        "domain": domain,
        "revision": revision,
        "official_commit": commit,
        "official_scorer_sha256": scorer_sha,
        "results": [],
    }
    target = out / "summary.json"
    save(target, report)
    try:
        prefix = f"{track}/{domain}"
        snapshot_download(
            repo_id=DATASET,
            repo_type="dataset",
            revision=revision,
            local_dir=data,
            allow_patterns=[f"{prefix}/documents.jsonl", f"{prefix}/*dev*"],
            token=False,
        )
        for subtrack, history in CASES[track]:
            case = f"{subtrack}-{'history' if history else 'current'}"
            run_dir = out / case
            local = run_release(data, run_dir, subtrack, "dev", domains=[domain], history=history, cache=cache)
            cmd = [
                sys.executable,
                str(scorer),
                "--data",
                str(data),
                "--runs",
                str(run_dir),
                "--subtrack",
                subtrack,
                "--split",
                "dev",
                "--domains",
                domain,
            ]
            ref = json.loads(subprocess.check_output(cmd, text=True, encoding="utf-8"))
            save(run_dir / "official.json", ref)
            compare(local, ref)
            row = local["per_domain"][domain]
            report["results"].append(
                {
                    "case": case,
                    "documents": row["documents"],
                    "topics": row["topics"],
                    "ndcg_at_10": row["ndcg_cut_10"],
                    "run_sha256": row["run_sha256"],
                    "index_reused": row["index_reused"],
                    "index_seconds": row["index_seconds"],
                    "search_seconds": row["search_seconds"],
                    "scorer_parity": True,
                }
            )
            save(target, report)
            print(json.dumps(report["results"][-1]), flush=True)
        report["status"] = "passed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        save(target, report)


def aggregate(plan_file: Path, artifacts: Path, out: Path) -> None:
    expected = json.loads(plan_file.read_text(encoding="utf-8"))
    inventory = [(entry["track"], entry["domain"]) for entry in expected["include"]]
    if len(set(inventory)) != sum(TRACK_COUNTS.values()) or len(inventory) != len(set(inventory)):
        raise ValueError("invalid domain inventory")
    for track, count in TRACK_COUNTS.items():
        if sum(t == track for t, _ in inventory) != count:
            raise ValueError(f"invalid domain count: {track}")
    rows: dict[str, list[dict[str, Any]]] = {}
    missing = []
    scorer_hashes = set()
    for entry in expected["include"]:
        track, domain = entry["track"], entry["domain"]
        folder = artifacts / f"reteco-domain-{track}-{domain}"
        path = folder / "summary.json"
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            if (
                item["status"] != "passed"
                or item["revision"] != expected["revision"]
                or item["official_commit"] != expected["official_commit"]
                or item["track"] != track
                or item["domain"] != domain
            ):
                raise ValueError("incomplete or incompatible shard")
            cases = {f"{s}-{'history' if h else 'current'}" for s, h in CASES[track]}
            if len(item["results"]) != len(cases) or {r["case"] for r in item["results"]} != cases:
                raise ValueError("case coverage mismatch")
            for row in item["results"]:
                score = row["ndcg_at_10"]
                if not row["scorer_parity"] or not math.isfinite(score) or not 0 <= score <= 1:
                    raise ValueError("invalid scorer result")
                case_dir = folder / row["case"]
                local = json.loads((case_dir / "report.json").read_text(encoding="utf-8"))
                ref = json.loads((case_dir / "official.json").read_text(encoding="utf-8"))
                compare(local, ref)
                detail = local["per_domain"][domain]
                subtrack = row["case"].split("-")[0]
                run_path = case_dir / track / domain / f"run_{subtrack}_dev.trec"
                with run_path.open("rb") as stream:
                    run_sha = hashlib.file_digest(stream, "sha256").hexdigest()
                if (
                    local["status"] != "completed"
                    or set(local["per_domain"]) != {domain}
                    or detail["run_sha256"] != run_sha
                    or row["run_sha256"] != run_sha
                    or detail["ndcg_cut_10"] != score
                    or detail["topics"] != row["topics"]
                    or detail["documents"] != row["documents"]
                ):
                    raise ValueError("shard artifact integrity mismatch")
            scorer_hashes.add(item["official_scorer_sha256"])
            for row in item["results"]:
                rows.setdefault(row["case"], []).append({"domain": domain, **row})
        except (OSError, ValueError, KeyError, TypeError) as exc:
            missing.append({"track": track, "domain": domain, "error": str(exc)})
    totals = {
        case: {
            "domains": len(items),
            "documents": sum(r["documents"] for r in items),
            "topics": sum(r["topics"] for r in items),
            "macro_ndcg_at_10": mean(r["ndcg_at_10"] for r in items),
            "per_domain": items,
        }
        for case, items in sorted(rows.items())
    }
    complete = not missing and len(scorer_hashes) == 1 and len(totals) == 4
    result = {
        "status": "passed" if complete else "incomplete",
        "revision": expected["revision"],
        "official_commit": expected["official_commit"],
        "missing_or_failed": missing,
        "official_scorer_hashes": sorted(scorer_hashes),
        "partial_scores": not complete,
        "results": totals,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    save(out, result)
    print(json.dumps({k: v for k, v in result.items() if k != "results"}), flush=True)
    if not complete:
        raise ValueError("full evaluation incomplete; do not report as full score")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--github-output", type=Path)
    d = sub.add_parser("domain")
    d.add_argument("--track", choices=sorted(CASES), required=True)
    d.add_argument("--domain", required=True)
    d.add_argument("--revision", required=True)
    for name in ("official", "data", "out", "cache"):
        d.add_argument(f"--{name}", type=Path, required=True)
    a = sub.add_parser("aggregate")
    a.add_argument("--plan", type=Path, required=True)
    a.add_argument("--artifacts", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "plan":
        plan(args.out, args.github_output)
    elif args.command == "domain":
        run_domain(args.track, args.domain, args.revision, args.official, args.data, args.out, args.cache)
    else:
        aggregate(args.plan, args.artifacts, args.out)


if __name__ == "__main__":
    main()
