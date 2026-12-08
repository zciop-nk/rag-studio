"""Strict representative RETECO protected-graph comparison."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import mean
from typing import Any

from studio_generalization import write


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def compare(before: Path, after: Path) -> dict[str, Any]:
    old, new = load(before / "summary.json"), load(after / "summary.json")
    if old["status"] != "passed" or new["status"] != "passed":
        raise ValueError("incomplete official scorer run")
    for key in ("dataset_revision", "official_commit", "official_scorer_sha256", "candidate_specs"):
        if old[key] != new[key]:
            raise ValueError(f"protected benchmark identity mismatch: {key}")
    left = {(row["case"], row["candidate"]): row for row in old["cases"]}
    right = {(row["case"], row["candidate"]): row for row in new["cases"]}
    if len(left) != 12 or left.keys() != right.keys():
        raise ValueError("expected 4 representative cases x 3 candidates")
    report: dict[str, Any] = {"passed": True, "scope": "representative_public_dev", "cases": []}
    for (case, name), ref in left.items():
        candidate = right[case, name]
        for key in ("input_sha256", "config_hash", "topics", "documents"):
            if ref[key] != candidate[key]:
                raise ValueError(f"input changed: {case}/{name}/{key}")
        if not ref["scorer_parity"] or not candidate["scorer_parity"]:
            raise ValueError("official scorer parity missing")
        a = load(before / case / name / "query_diagnosis.json")
        b = load(after / case / name / "query_diagnosis.json")
        if not a or a.keys() != b.keys():
            raise ValueError("query IDs changed")
        deltas = {qid: b[qid]["ndcg_at_10"] - row["ndcg_at_10"] for qid, row in a.items()}
        if not all(math.isfinite(d) for d in deltas.values()):
            raise ValueError("nonfinite score")
        changed = [qid for qid, row in a.items() if row["final_top10"] != b[qid]["final_top10"]]
        worsened = [qid for qid, delta in deltas.items() if delta < -1e-12]
        row = {
            "case": case,
            "candidate": name,
            "queries": len(a),
            "before": ref["ndcg_cut_10"],
            "after": candidate["ndcg_cut_10"],
            "mean_delta": mean(deltas.values()),
            "changed_rank_ids": changed,
            "worsened_ids": worsened,
            "passed": not changed and not worsened,
            "official_scorer_parity": True,
        }
        report["cases"].append(row)
        report["passed"] &= row["passed"]
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    result = compare(args.before, args.after)
    write(args.out, result)
    for row in result["cases"]:
        print(json.dumps(row), flush=True)
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
