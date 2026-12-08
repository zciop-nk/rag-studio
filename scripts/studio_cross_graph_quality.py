"""Run actual installed Cross-Encoder graph on two RRF settings; compare paired development scores."""

from __future__ import annotations

import argparse
import importlib
import json
import math
import time
from pathlib import Path
from statistics import mean

from studio_generalization import RELEASES, load_hf, spec_for, write

from rag_studio.application import model_library, pipelines
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine
from rag_studio.runtime.cross_encoder import CrossEncoder, rerank_prefix


def graph(k: int, weight: float | None) -> PipelineSpec:
    raw = spec_for("dense_hybrid").model_dump(mode="json")
    next(n for n in raw["nodes"] if n["id"] == "fuse")["params"]["k"] = k
    if weight is not None:
        raw["nodes"].append({"id": "ce", "type": "rerank.cross", "params": {"prefix": 20, "weight": weight}})
        raw["edges"] += [["q", "ce"], ["fuse", "ce"]]
        raw["lanes"]["online"].append("ce")
    return PipelineSpec.model_validate(raw)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(RELEASES), required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    corpus, queries, qrels, provenance = load_hf(args.dataset, RELEASES[args.dataset][0], args.cache)
    model_library.download(args.models)
    cross = model_library.download_cross(args.models)
    pipelines.configure_models(args.models)
    model = pipelines.cross_factory()
    assert model.REVISION == CrossEncoder.REVISION
    tuned_k = 10 if args.dataset == "scifact" else 30
    candidates = [(60, None), (tuned_k, None), (60, 0.25), (tuned_k, 0.25)]
    specs = {str((k, w)): graph(k, w) for k, w in candidates}
    art = engine.build_offline(graph(60, None), corpus, pipelines.embedder_factory)
    report = {"dataset": args.dataset, "provenance": provenance, "cross_model": cross, "results": []}
    scores = {}
    for k, w in candidates:
        name = str((k, w))
        spec = specs[name]
        run = {}
        times = []
        for i, (qid, question) in enumerate(queries.items(), 1):
            start = time.perf_counter()
            ranked, stages, _ = engine.run_online(
                spec, art, question, pipelines.embedder_factory, cross_encoder=pipelines.cross_factory
            )
            times.append((time.perf_counter() - start) * 1000)
            ids = [c.chunk_id for c in ranked]
            if w is not None:
                before = [c.chunk_id for c in stages[-2].candidates]
                assert set(ids) == set(before) and len(ids) == len(before)
                if i == 1:
                    raw_scores = model.scores(question, [art.corpus[cid].text for cid in before[:20]])
                    assert ids == rerank_prefix(before, raw_scores, w)
            run[qid] = {cid: 1 / rank for rank, cid in enumerate(ids, 1)}
            if i % 50 == 0:
                print(f"{args.dataset} {name}: {i}/{len(queries)}", flush=True)
        official = importlib.import_module("pytrec_eval").RelevanceEvaluator(qrels, {"ndcg_cut.10", "recall.10"})
        measured = official.evaluate(run)
        scores[name] = {qid: float(measured[qid]["ndcg_cut_10"]) for qid in qrels}
        baseline = scores[str((60, None))]
        tuned = scores.get(str((tuned_k, None)), baseline)
        paired = [value - baseline[qid] for qid, value in scores[name].items()]
        against_tuned = [value - tuned[qid] for qid, value in scores[name].items()]
        row = {
            "k": k,
            "weight": w,
            "ndcg": mean(scores[name].values()),
            "recall": mean(float(measured[qid]["recall_10"]) for qid in qrels),
            "delta_vs_baseline": mean(paired),
            "worse_vs_baseline": sum(v < -1e-12 for v in paired),
            "delta_vs_tuned_rrf": mean(against_tuned),
            "worse_vs_tuned_rrf": sum(v < -1e-12 for v in against_tuned),
            "p95_ms": sorted(times)[math.ceil(len(times) * 0.95) - 1],
            "queries": len(qrels),
            "config_hash": spec.config_hash(),
        }
        report["results"].append(row)
        write(args.out / "summary.json", report)
        print(json.dumps(row), flush=True)
    report["scope"] = "exposed public development; descriptive paired comparison only; no automatic activation"
    write(args.out / "summary.json", report)


if __name__ == "__main__":
    main()
