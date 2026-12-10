"""Fixed public HotpotQA comparison of explicit references and opt-in bridge terms."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from studio_generalization import write
from studio_hotpot_audit import aggregate, evaluate_one, graph, inputs, read_rows, validate_gold

from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fresh", action="store_true", help="fixed new 192:384 cohort, no parameter tuning")
    args = p.parse_args()
    rows, digest = read_rows(args.cache, sample=384 if args.fresh else 192)
    args.out.mkdir(parents=True, exist_ok=True)
    reports = []
    offsets = (192, 256, 320) if args.fresh else (0, 64, 128)
    for offset in offsets:
        sampled = rows[offset : offset + 64]
        eligible, issues = validate_gold(sampled, sentence_level=False)
        if not eligible:
            raise ValueError("no valid document judgments in fixed cohort")
        corpus, cases = inputs(eligible, document_gold_only=True)
        baseline = graph("multihop")
        raw = baseline.model_dump(mode="json")
        next(n for n in raw["nodes"] if n["id"] == "bm")["params"]["bridge_terms"] = True
        candidate = PipelineSpec.model_validate(raw)
        art = engine.build_offline(baseline, corpus)
        old = [evaluate_one(baseline, art, case, qid) for qid, case in cases.items()]
        new = [evaluate_one(candidate, art, case, qid, include_bridge=True) for qid, case in cases.items()]
        assert [d["id"] for d in old] == [d["id"] for d in new]
        metrics = ("recall5", "all5", "ndcg5")
        decisions = [d["bridge_decision"] for d in new if d["bridge_decision"] is not None]
        row = {
            "offset": offset,
            "questions": len(cases),
            "sampled_questions": len(sampled),
            "annotation_issues": issues,
            "excluded_questions": len(sampled) - len(eligible),
            "documents": len(corpus),
            "baseline": aggregate(old),
            "bridge": aggregate(new),
            "scope": "fixed new cohort" if args.fresh else "previously observed bridge development cohort",
            "bridge_decisions": {
                "evaluated": len(decisions),
                "considered": sum(d["considered"] for d in decisions),
                "eligible": sum(d["eligible"] for d in decisions),
                "searched": sum(d["searched"] for d in decisions),
                "accepted": sum(d["accepted"] for d in decisions),
            },
            "worsened": {m: sum(b[m] < a[m] - 1e-12 for a, b in zip(old, new, strict=True)) for m in metrics},
            "improved": {m: sum(b[m] > a[m] + 1e-12 for a, b in zip(old, new, strict=True)) for m in metrics},
            "sample_ids": list(cases),
            "automatic_promotion": False,
        }
        reports.append(row)
        write(args.out / f"details-{offset}.json", {"baseline": old, "bridge": new})
        print(json.dumps(row), flush=True)
    write(args.out / "summary.json", {"sha256": digest, "reports": reports, "automatic_promotion": False})


if __name__ == "__main__":
    main()
