"""Public HotpotQA fixed 128-question corrective retrieval comparison."""

from __future__ import annotations

import argparse
from pathlib import Path
from statistics import mean

from studio_generalization import write
from studio_hotpot_audit import evaluate_one, graph, inputs, read_rows

from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine, improvement_guard


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    source, digest = read_rows(args.cache)
    corpus, cases = inputs(source)
    baseline = graph("bm25")
    raw = baseline.model_dump(mode="json")
    node = next(n for n in raw["nodes"] if n["type"] == "retrieve.bm25")
    node["type"] = "retrieve.corrective"
    corrected = PipelineSpec.model_validate(raw)
    art = engine.build_offline(baseline, corpus)
    a = {qid: evaluate_one(baseline, art, case, qid) for qid, case in cases.items()}
    b = {qid: evaluate_one(corrected, art, case, qid) for qid, case in cases.items()}

    def values(rows):
        return {
            qid: {m: {"status": "scored", "value": row[m]} for m in ("recall5", "ndcg5")}
            for qid, row in rows.items()
        }

    gate = improvement_guard.compare(values(a), values(b), list(cases), ["recall5", "ndcg5"])
    result = {
        "dataset": "HotpotQA validation distractor, pooled 128",
        "file_sha256": digest,
        "summary": {
            key: {"baseline": mean(row[key] for row in a.values()), "corrective": mean(row[key] for row in b.values())}
            for key in ("recall5", "ndcg5", "ms")
        },
        "gate": gate,
        "rank_changes": sum(a[q]["ranked"] != b[q]["ranked"] for q in cases),
        "production_activation": False,
        "baseline": a,
        "corrective": b,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write(args.out, result)
    print({"summary": result["summary"], "passed": gate["passed"], "rank_changes": result["rank_changes"]})


if __name__ == "__main__":
    main()
