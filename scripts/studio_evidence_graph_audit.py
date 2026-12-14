"""Public HotpotQA source-backed graph comparison; no answer keys in graph construction."""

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
    args = p.parse_args()
    rows, digest = read_rows(args.cache, sample=384)
    args.out.mkdir(parents=True, exist_ok=True)
    reports = []
    for offset in (0, 64, 192, 256, 320):
        sampled = rows[offset : offset + 64]
        eligible, issues = validate_gold(sampled, sentence_level=False)
        corpus, cases = inputs(eligible, document_gold_only=True)
        base = graph("bm25")
        raw = base.model_dump(mode="json")
        node = next(n for n in raw["nodes"] if n["id"] == "bm")
        node["type"] = "retrieve.graph"
        candidate = PipelineSpec.model_validate(raw)
        art = engine.build_offline(base, corpus)
        old = [evaluate_one(base, art, case, qid) for qid, case in cases.items()]
        new = []
        reused = 0
        for qid, case in cases.items():
            reused += int(False in art.graph_titles)
            new.append(evaluate_one(candidate, art, case, qid))
        # Repeat with the same snapshot-local title index; rankings must be identical.
        repeat = [evaluate_one(candidate, art, case, qid) for qid, case in cases.items()]
        indexed_raw = candidate.model_dump(mode="json")
        indexed_raw["nodes"].append({"id": "graph", "type": "index.graph", "params": {}})
        next(n for n in indexed_raw["nodes"] if n["id"] == "bm")["type"] = "retrieve.graph_indexed"
        source = next(n["id"] for n in indexed_raw["nodes"] if n["type"] == "source.snapshot")
        indexed_raw["edges"] += [[source, "graph"], ["graph", "bm"]]
        indexed_raw["lanes"]["offline"].append("graph")
        indexed = PipelineSpec.model_validate(indexed_raw)
        indexed_art = engine.build_offline(indexed, corpus)
        persisted = [evaluate_one(indexed, indexed_art, case, qid) for qid, case in cases.items()]
        for first, second in zip(new, persisted, strict=True):
            assert {k: v for k, v in first.items() if k != "ms"} == {k: v for k, v in second.items() if k != "ms"}
        for first, second in zip(new, repeat, strict=True):
            assert {k: v for k, v in first.items() if k != "ms"} == {k: v for k, v in second.items() if k != "ms"}
        for case, report in zip(cases.values(), new, strict=True):
            _, _, notes = engine.run_online(candidate, art, case["question"])
            note = next(n for n in notes if n["kind"] == "evidence_graph")
            for path in note["paths"]:
                for edge in path["edges"]:
                    assert art.corpus[edge["source"]].text[edge["start"] : edge["end"]] == edge["text"]
            report["graph"] = note
        result = {
            "offset": offset,
            "questions": len(cases),
            "sampled_questions": len(sampled),
            "annotation_issues": issues,
            "scope": "development" if offset < 128 else "new to graph audit",
            "baseline": aggregate(old),
            "graph": aggregate(new),
            "warm_graph": aggregate(repeat),
            "persisted_graph": aggregate(persisted),
            "persisted_edges": sum(len(links) for links in indexed_art.graphs["graph"].values()),
            "title_index_reused": reused,
            "expanded": sum(bool(row["graph"]["added"]) for row in new),
            "improved": sum(b["recall5"] > a["recall5"] for a, b in zip(old, new, strict=True)),
            "worsened": sum(b["recall5"] < a["recall5"] for a, b in zip(old, new, strict=True)),
            "automatic_promotion": False,
        }
        reports.append(result)
        write(args.out / f"details-{offset}.json", {"baseline": old, "graph": new})
        print(json.dumps(result), flush=True)
    write(args.out / "summary.json", {"data_sha256": digest, "reports": reports, "automatic_promotion": False})


if __name__ == "__main__":
    main()
