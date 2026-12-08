"""Bounded lexical coverage correction. Coverage is a diagnostic proxy, not correctness."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .bm25 import BM25Index
from .fusion import rrf
from .reasoning import normalize_retry
from .tokenize import get_tokenizer


def retry(
    index: BM25Index,
    question: str,
    initial: list[tuple[str, float]],
    search: Callable[[str], list[tuple[str, float]]],
    k: int,
    quality_k: int,
    threshold: float,
) -> tuple[list[tuple[str, float]], dict[str, Any]]:
    tok = get_tokenizer(index.tokenizer_name)
    normalized = normalize_retry(question)
    terms = set(tok(normalized or question))
    positions = {cid: i for i, cid in enumerate(index.doc_ids)}

    def covered(rows: list[tuple[str, float]]) -> set[str]:
        top = {positions[cid] for cid, _ in rows[: min(k, quality_k)]}
        return {t for t in terms if any(i in index.postings.get(t, {}) for i in top)}

    before = covered(initial)
    ratio = len(before) / len(terms) if terms else 0.0
    detail: dict[str, Any] = {
        "attempted": False,
        "accepted": False,
        "before_coverage": ratio,
        "after_coverage": ratio,
        "reason": "sufficient_coverage" if terms else "no_terms",
    }
    if not terms or ratio >= threshold:
        return initial, detail
    missing = sorted(
        (t for t in terms - before if t in index.postings),
        key=lambda t: (-index.idf(t), t),
    )
    alternative = normalized if normalized and set(tok(normalized)) != set(tok(question)) else " ".join(missing)
    if not alternative or set(tok(alternative)) == set(tok(question)):
        return initial, {**detail, "reason": "no_distinct_query"}
    extra = search(alternative)
    combined = rrf([[cid for cid, _ in initial], [cid for cid, _ in extra]])[:k]
    alternate = rrf([[cid for cid, _ in extra]])[:k]
    best = max((combined, alternate), key=lambda rows: len(covered(rows)))
    gain = len(covered(best))
    accepted = gain > len(before)
    return (best if accepted else initial), {
        **detail,
        "attempted": True,
        "accepted": accepted,
        "query": alternative,
        "retry_ids": [cid for cid, _ in extra],
        "proposed_coverage": gain / len(terms),
        "after_coverage": gain / len(terms) if accepted else ratio,
        "reason": "coverage_gain" if accepted else "no_coverage_gain",
    }
