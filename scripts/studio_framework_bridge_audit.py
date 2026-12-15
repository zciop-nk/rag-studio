"""Optional local framework interoperability audit on pinned public HotpotQA validation."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import math
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from typing import Any, TypedDict

from studio_generalization import write
from studio_hotpot_audit import graph, inputs, read_rows

from rag_studio.adapters.langchain_bridge import retriever
from rag_studio.runtime import engine, generate, improvement_guard, portable_frameworks


def native_rows(spec, art, cases):
    result = {}
    for qid, case in cases.items():
        hits, _, _ = engine.run_online(spec, art, case["question"])
        result[qid] = [h.chunk_id for h in hits]
    return result


def measure(ranked, cases):
    results = {}
    for qid, ids in ranked.items():
        gold = set(cases[qid]["gold"])
        if not gold or len(ids) != len(set(ids)):
            raise ValueError("invalid evaluation")
        ideal = sum(1 / math.log2(i + 2) for i in range(min(5, len(gold))))
        dcg = sum(1 / math.log2(i + 2) for i, cid in enumerate(ids[:5]) if cid in gold)
        results[qid] = {
            "recall": {"status": "scored", "value": len(gold.intersection(ids[:5])) / len(gold)},
            "ndcg": {"status": "scored", "value": dcg / ideal},
        }
    return results


class State(TypedDict):
    index: int
    reports: list[dict[str, Any]]
    evaluated: dict[str, Any]
    baseline: dict[str, Any]


def langgraph_run(corpus, cases):
    lg = importlib.import_module("langgraph.graph")
    kinds = ("bm25", "adaptive", "decompose")
    base_spec = graph("bm25")
    base_art = engine.build_offline(base_spec, corpus)
    original = native_rows(base_spec, base_art, cases)
    baseline = measure(original, cases)

    def evaluate(state: State) -> dict[str, Any]:
        kind = kinds[state["index"]]
        spec = graph(kind)
        art = engine.build_offline(spec, corpus)
        bridge = retriever(spec, art)

        def portable_search(question, history=None):
            hits, _, _ = engine.run_online(spec, art, question, history=history)
            return [
                {
                    "chunk_id": h.chunk_id,
                    "rank": h.rank,
                    "score": h.score,
                    "text": art.corpus[h.chunk_id].text,
                    "meta": art.corpus[h.chunk_id].meta,
                }
                for h in hits
            ]

        portable_chain = portable_frameworks.as_langchain(portable_search)
        portable_graph = portable_frameworks.as_langgraph(portable_search)
        ranked = {}
        for qid, case in cases.items():
            docs = bridge.invoke(case["question"])
            ranked[qid] = [doc.metadata["chunk_id"] for doc in docs]
            other = portable_chain.invoke(case["question"])
            state = portable_graph.invoke({"question": case["question"]})
            if [doc.metadata["chunk_id"] for doc in other] != ranked[qid]:
                raise ValueError("portable chain changed ranking")
            if [hit["chunk_id"] for hit in state["candidates"]] != ranked[qid]:
                raise ValueError("portable graph changed ranking")
            if any(doc.page_content != art.corpus[doc.metadata["chunk_id"]].text for doc in docs):
                raise ValueError("document identity changed")
        if ranked != native_rows(spec, art, cases):
            raise ValueError("LangChain bridge changed ranked results")
        return {"evaluated": {"kind": kind, "ranked": ranked, "values": measure(ranked, cases)}}

    def gate(state: State) -> dict[str, Any]:
        candidate = state["evaluated"]
        result = improvement_guard.compare(state["baseline"], candidate["values"], list(cases), ["recall", "ndcg"])
        gain = sum(len(m["improved_ids"]) for m in result["metrics"].values())
        if candidate["kind"] == "bm25" and (not result["passed"] or candidate["ranked"] != original):
            raise ValueError("baseline adapter regression")
        report = {**candidate, "gate": result, "eligible": result["passed"] and gain > 0}
        return {"reports": [*state["reports"], report], "index": state["index"] + 1}

    def next_step(state: State) -> str:
        return "evaluate" if state["index"] < len(kinds) else lg.END

    builder = lg.StateGraph(State)
    builder.add_node("evaluate", evaluate)
    builder.add_node("gate", gate)
    builder.add_edge(lg.START, "evaluate")
    builder.add_edge("evaluate", "gate")
    builder.add_conditional_edges("gate", next_step)
    compiled = builder.compile()
    result = compiled.invoke({"index": 0, "reports": [], "evaluated": {}, "baseline": baseline})
    if result["index"] != len(kinds):
        raise ValueError("incomplete graph")
    return {
        "versions": {n: version(n) for n in ("langchain-core", "langgraph")},
        "reports": result["reports"],
        "external_model_calls": 0,
        "production_activation": False,
        "portable_chain_and_graph_rank_parity": True,
    }


async def ragas_run(corpus, cases):
    metrics = importlib.import_module("ragas.metrics.collections")
    legacy = importlib.import_module("ragas.metrics")
    sample = importlib.import_module("ragas.dataset_schema").SingleTurnSample
    string_score = metrics.NonLLMStringSimilarity(distance_measure=metrics.DistanceMeasure.LEVENSHTEIN)
    exact_score = metrics.ExactMatch()
    id_score = legacy.IDBasedContextRecall()
    spec = graph("bm25")
    art = engine.build_offline(spec, corpus)
    ranked = native_rows(spec, art, cases)
    baseline = measure(ranked, cases)
    details = []
    for qid, case in cases.items():
        ids = ranked[qid][:5]
        answer = generate.extractive(
            case["question"], [generate.EvidenceItem(cid, art.corpus[cid].text) for cid in ids], tokenizer="char_bigram"
        )
        response = answer.answer or ""
        recall = float(
            await id_score.single_turn_ascore(sample(retrieved_context_ids=ids, reference_context_ids=case["gold"]))
        )
        if not math.isclose(recall, baseline[qid]["recall"]["value"], abs_tol=1e-12):
            raise ValueError("Ragas ID recall differs")
        similarity = (
            float((await string_score.ascore(reference=case["answer"], response=response)).value) if response else 0.0
        )
        exact = (
            float((await exact_score.ascore(reference=case["answer"], response=response)).value) if response else 0.0
        )
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (recall, similarity, exact)):
            raise ValueError("non-finite or out-of-range metric")
        details.append(
            {
                "id": qid,
                "ranked": ids,
                "id_recall": recall,
                "string_similarity": similarity,
                "exact": exact,
                "answer_status": answer.status,
            }
        )
    return {
        "versions": {"ragas": version("ragas")},
        "details": details,
        "averages": {key: mean(d[key] for d in details) for key in ("id_recall", "string_similarity", "exact")},
        "external_model_calls": 0,
        "note": "Deterministic text metrics; not semantic correctness or faithfulness.",
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("chain-graph", "ragas"), required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    rows, digest = read_rows(args.cache)
    corpus, cases = inputs(rows[:16])
    report = langgraph_run(corpus, cases) if args.mode == "chain-graph" else asyncio.run(ragas_run(corpus, cases))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write(
        args.out,
        {"dataset": "HotpotQA validation distractor", "file_sha256": digest, "case_ids": list(cases), **report},
    )
    print(f"{args.mode}: {len(cases)} public validation questions", flush=True)


if __name__ == "__main__":
    main()
