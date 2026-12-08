"""Real Studio weighted-RRF search on fixed public development data.

All nine candidate configurations are fixed in advance. Test splits are not loaded.
The confirmation partition is within previously measured public development data,
not an independent held-out competition test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from statistics import mean
from typing import Any

from studio_generalization import RELEASES, evaluate, load_hf, spec_for, write

from rag_studio.application import model_library, pipelines
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine

GRID = [(k, w) for k in (10, 30, 60) for w in (0.25, 0.5, 0.75)]
BASELINE = (60, 0.5)
MAX_REGRESSION = 0.10


def partition(ids: list[str]) -> tuple[list[str], list[str]]:
    ordered = sorted(ids, key=lambda q: (hashlib.sha256(("rs-fusion-v1:" + q).encode()).hexdigest(), q))
    cut = max(1, min(len(ids) - 1, round(len(ids) * 0.7)))
    if len(ids) < 2:
        raise ValueError("need two or more queries")
    return ordered[:cut], ordered[cut:]


def paired(baseline: dict, candidate: dict, ids: list[str]) -> dict[str, Any]:
    if baseline.keys() != candidate.keys() or not ids or not set(ids) <= baseline.keys():
        raise ValueError("unmatched candidate queries")
    deltas = [candidate[q]["ndcg_at_10"] - baseline[q]["ndcg_at_10"] for q in ids]
    worse = sum(d < -1e-12 for d in deltas)
    return {
        "queries": len(ids),
        "baseline": mean(baseline[q]["ndcg_at_10"] for q in ids),
        "quality": mean(candidate[q]["ndcg_at_10"] for q in ids),
        "delta": mean(deltas),
        "improved": sum(d > 1e-12 for d in deltas),
        "worsened": worse,
        "unchanged": sum(abs(d) <= 1e-12 for d in deltas),
        "regression_ratio": worse / len(ids),
    }


def candidate_spec(k: int, weight: float) -> PipelineSpec:
    raw = spec_for("dense_hybrid").model_dump(mode="json")
    fusion = next(node for node in raw["nodes"] if node["type"] == "fuse.rrf")
    fusion["params"].update(k=k, dense_weight=weight)
    return PipelineSpec.model_validate(raw)


def benchmark(dataset: str, cache: Path, models: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    split = RELEASES[dataset][0]
    corpus, queries, qrels, provenance = load_hf(dataset, split, cache)
    tune, confirm = partition(list(queries))
    report: dict[str, Any] = {
        "status": "running",
        "dataset": dataset,
        "split": split,
        "scope": "public development partition; previous full split exposed; not blind test",
        "provenance": provenance,
        "documents": len(corpus),
        "queries": len(queries),
        "partition": {"tuning": tune, "confirmation": confirm},
        "baseline": {"k": BASELINE[0], "dense_weight": BASELINE[1]},
        "max_regression_ratio": MAX_REGRESSION,
        "results": [],
    }
    summary = out / "summary.json"
    write(summary, report)
    try:
        manifest = model_library.download(models)
        if model_library.installed(models, verify=True) != manifest:
            raise ValueError("model integrity check failed")
        pipelines.configure_models(models)
        model = pipelines.embedder_factory(model_library.MODEL)
        report["model"] = {"id": model.model_id, "revision": model.revision, "dim": model.dim}
        started = time.perf_counter()
        art = engine.build_offline(candidate_spec(*BASELINE), corpus, pipelines.embedder_factory)
        report["shared_index_seconds"] = time.perf_counter() - started
        baseline: dict = {}
        for k, weight in [BASELINE, *(c for c in GRID if c != BASELINE)]:
            spec = candidate_spec(k, weight)
            if spec.config_hash("offline") != art.offline_hash:
                raise ValueError("candidate unexpectedly changes offline graph")
            print(f"{dataset} k={k} dense_weight={weight}", flush=True)
            metrics, details = evaluate(spec, art, queries, qrels)
            if (k, weight) == BASELINE:
                baseline = details
            row = {
                "k": k,
                "dense_weight": weight,
                "config_hash": spec.config_hash(),
                **metrics,
                "tuning": paired(baseline, details, tune),
                "confirmation": paired(baseline, details, confirm),
                "all": paired(baseline, details, list(queries)),
                "independent_ndcg_parity": True,
            }
            write(out / f"k{k}-w{weight}-diagnosis.json", details)
            report["results"].append(row)
            write(summary, report)
            print(json.dumps(row), flush=True)
        # Only tuning data selects a candidate. Confirmation is a gate, not a second search.
        eligible = [
            row
            for row in report["results"]
            if row["tuning"]["delta"] > 1e-12 and row["tuning"]["regression_ratio"] <= MAX_REGRESSION
        ]
        selected = max(
            eligible,
            key=lambda row: (row["tuning"]["delta"], -row["tuning"]["regression_ratio"], -row["k"]),
            default=None,
        )
        report["tuning_selection"] = selected
        report["confirmed_improvement"] = bool(
            selected
            and selected["confirmation"]["delta"] > 1e-12
            and selected["confirmation"]["regression_ratio"] <= MAX_REGRESSION
            and selected["all"]["delta"] > 1e-12
        )
        report["status"] = "passed"
        print(
            json.dumps(
                {
                    "selection": selected,
                    "confirmed_improvement": report["confirmed_improvement"],
                    "automatic_activation": False,
                }
            ),
            flush=True,
        )
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        write(summary, report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(RELEASES), required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    benchmark(args.dataset, args.cache, args.models, args.out)


if __name__ == "__main__":
    main()
