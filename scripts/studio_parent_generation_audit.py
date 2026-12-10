"""Actual model comparison of old merged versus individually attributed adjacent evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from statistics import mean

from studio_generalization import write
from studio_generation_diagnostics import BASE, run_model, score
from studio_hotpot_audit import graph, read_rows, validate_gold

from rag_studio.application.query import _precise_evidence as _evidence
from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import engine, generate, improvement_guard, llm


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--offset", type=int, default=48)
    p.add_argument("--focused", action="store_true", help="compare structured and citation-limited prompts")
    args = p.parse_args()
    rows, digest = read_rows(args.cache, sample=max(128, args.offset + 12))
    if args.offset < 0 or args.offset + 12 > len(rows):
        raise ValueError("invalid audit slice")
    corpus = {}
    cases = {}
    sampled = rows[args.offset : args.offset + 12]
    eligible, issues = validate_gold(sampled, sentence_level=True)
    if not eligible:
        raise ValueError("no valid sentence judgments in fixed cohort")
    for row in eligible:
        by_title = {}
        for title, sentences in zip(row["context"]["title"], row["context"]["sentences"], strict=True):
            rev = hashlib.sha256(json.dumps([title, sentences], ensure_ascii=False).encode()).hexdigest()
            ids = []
            for seq, sentence in enumerate(sentences):
                cid = f"{rev}:{seq}"
                ids.append(cid)
                corpus[cid] = engine.ChunkRecord(cid, sentence, {"revision_id": rev, "seq": seq})
            by_title[title] = ids
        facts = row["supporting_facts"]
        gold = {by_title[t][i] for t, i in zip(facts["title"], facts["sent_id"], strict=True)}
        cases[row["id"]] = {"question": row["question"], "answer": row["answer"], "gold": gold}
    raw = graph("bm25").model_dump(mode="json")
    raw["nodes"] += [
        {"id": "parent", "type": "expand.parent", "params": {"window": 1}},
        {"id": "answer", "type": "answer.llm", "params": {}},
    ]
    raw["edges"] += [["bm", "parent"], ["parent", "answer"], ["q", "answer"]]
    raw["lanes"]["online"] += ["parent", "answer"]
    spec = PipelineSpec.model_validate(raw)
    art = engine.build_offline(spec, list(corpus.values()))
    config = llm.ProviderConfig("ollama", BASE, "qwen2.5:1.5b", timeout=120)
    assert not config.paid
    details = []
    profiles = (
        ("legacy", "precise_structured", "precise_focused")
        if args.focused
        else ("legacy", "precise", "grouped", "precise_concise", "precise_structured")
    )
    values: dict[str, dict] = {profile: {} for profile in profiles}
    for qid, case in cases.items():
        hits, _, notes = engine.run_online(spec, art, case["question"])
        ctx = {g["chunk_id"]: g["context"] for n in notes if n["kind"] == "expansions" for g in n["groups"]}
        legacy = []
        for hit in hits[:5]:
            text = "\n".join(art.corpus[c].text for c in ctx.get(hit.chunk_id, [hit.chunk_id]))
            legacy.append(generate.EvidenceItem(hit.chunk_id, text))
        precise = _evidence(hits, art, notes, 5, spec)
        assert len({e.chunk_id for e in precise}) == len(precise)
        assert all(e.text == art.corpus[e.chunk_id].text for e in precise)
        actual_ids = {c for h in hits[:5] for c in ctx.get(h.chunk_id, [h.chunk_id])}
        assert {e.chunk_id for e in precise} == actual_ids
        # Only reorder already validated spans. Preserve adjacency without merging source IDs.
        by_id = {item.chunk_id: item for item in precise}
        ordered = list(dict.fromkeys(cid for hit in hits[:5] for cid in ctx.get(hit.chunk_id, [hit.chunk_id])))
        grouped = [by_id[cid] for cid in ordered if cid in by_id]
        seen = {item.chunk_id for item in grouped}
        grouped.extend(item for item in precise if item.chunk_id not in seen)
        assert {item.chunk_id for item in grouped} == set(by_id)
        assert len(grouped) == len(precise)
        variants = (
            ("legacy", legacy, "grounded"),
            ("precise", precise, "grounded"),
            ("grouped", grouped, "grounded"),
            ("precise_concise", precise, "concise"),
            ("precise_structured", precise, "structured"),
            ("precise_focused", precise, "structured_focused"),
        )
        for profile, evidence, prompt in variants:
            if profile not in values:
                continue
            start = time.perf_counter()
            result, _, tin, tout = run_model(config, case["question"], evidence, prompt)
            assert not generate.verify_citations(result.citations, [e.chunk_id for e in evidence])
            citations = set(result.citations)
            # Legacy anchor citations represent the entire merged span, not one sentence.
            # Expand cited spans only for evaluation; never use gold to choose evidence.
            cited_spans = (
                {cid for anchor in citations for cid in ctx.get(anchor, [anchor])} if profile == "legacy" else citations
            )
            em, f1 = score(result.answer or "", case["answer"])
            metrics = {
                "em": em,
                "f1": f1,
                "citation_precision": len(citations & case["gold"]) / len(citations) if citations else 0.0,
                "citation_recall": len(citations & case["gold"]) / len(case["gold"]),
                "span_precision": len(cited_spans & case["gold"]) / len(cited_spans) if cited_spans else 0.0,
                "span_recall": len(cited_spans & case["gold"]) / len(case["gold"]),
            }
            values[profile][qid] = {
                m: {"status": "failed" if result.status == "error" else "scored", "value": v}
                for m, v in metrics.items()
            }
            details.append(
                {
                    "id": qid,
                    "profile": profile,
                    **metrics,
                    "status": result.status,
                    "citation_count": len(citations),
                    "evidence_count": len(evidence),
                    "tokens": [tin, tout],
                    "ms": (time.perf_counter() - start) * 1000,
                }
            )
    summary = {
        profile: {
            m: mean(row[m] for row in details if row["profile"] == profile)
            for m in ("em", "f1", "citation_precision", "citation_recall", "span_precision", "span_recall", "ms")
        }
        for profile in values
    }
    metrics = ["em", "f1", "span_precision", "span_recall"]
    gates = {
        profile: improvement_guard.compare(values["legacy"], values[profile], list(cases), metrics)
        for profile in profiles
        if profile != "legacy"
    }
    report = {
        "data_sha256": digest,
        "questions": len(cases),
        "sampled_questions": len(sampled),
        "annotation_issues": issues,
        "excluded_questions": len(sampled) - len(eligible),
        "chunks": len(corpus),
        "model": config.model,
        "summary": summary,
        "gates": gates,
        "offset": args.offset,
        "sample_ids": list(cases),
        "focused": args.focused,
        "details": details,
        "production_activation": False,
        "legacy_citation_scope": "anchor ID metrics retained; span metrics expand all cited merged sentences",
        "comparison_scope": "span metrics compare all source sentences covered by citations, not entailment",
        "scope": "sentence-level HotpotQA public validation; actual local model; not official QA score",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write(args.out, report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("details", "gates")}), flush=True)


if __name__ == "__main__":
    main()
