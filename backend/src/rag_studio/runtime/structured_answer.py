"""Experimental structured generation parser; not enabled in the product."""

from __future__ import annotations

import json
from collections.abc import Sequence

from .generate import ABSTAIN_TOKEN, CITE, EvidenceItem, GenResult, suspicious


def schema(count: int) -> dict:
    if count < 1:
        raise ValueError("at least one evidence item required")
    return {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["answered", "abstained"]},
            "answer": {"type": "string"},
            "citations": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": count}},
        },
        "required": ["status", "answer", "citations"],
        "additionalProperties": False,
    }


def _unique(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def parse(text: str, evidence: Sequence[EvidenceItem]) -> GenResult:
    notes = {"injection_suspected": suspicious(evidence)}

    def error(code: str) -> GenResult:
        return GenResult(None, [], "error", error={"code": code, "retryable": True}, notes=notes)

    try:
        row = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, TypeError):
        return error("INVALID_JSON")
    if not isinstance(row, dict) or set(row) != {"status", "answer", "citations"}:
        return error("INVALID_SCHEMA")
    status, answer, citations = row["status"], row["answer"], row["citations"]
    if not isinstance(answer, str) or not isinstance(citations, list):
        return error("INVALID_SCHEMA")
    if any(type(n) is not int or not 1 <= n <= len(evidence) for n in citations):
        return error("CITATION_FORGED")
    if status == "abstained" and not answer.strip() and not citations:
        return GenResult(None, [], "abstained", notes=notes)
    if status != "answered" or not answer.strip() or answer.strip().startswith(ABSTAIN_TOKEN) or CITE.search(answer):
        return error("INVALID_SCHEMA")
    if not citations:
        return error("CITATION_MISSING")
    # Citations refer to actual supplied documents; this is not an entailment guarantee.
    ids = list(dict.fromkeys(evidence[n - 1].chunk_id for n in citations))
    return GenResult(answer.strip(), ids, "answered", notes=notes)
