"""Deterministic OCR evaluation. Labels describe supplied samples, never inferred writer identity."""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from typing import Any

GROUPS = {"printed", "handwritten_child", "handwritten_adult", "handwritten_unknown", "mixed"}
MAX_CHARS = 10000


def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")


def edit_distance(a: str, b: str) -> int:
    if len(a) > MAX_CHARS or len(b) > MAX_CHARS:
        raise ValueError("OCR evaluation text exceeds per-sample limit")
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        curr = [i]
        for j, y in enumerate(b, 1):
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + (x != y)))
        prev = curr
    return prev[-1]


def evaluate(samples: list[dict[str, Any]]) -> dict[str, Any]:
    if not samples:
        raise ValueError("OCR evaluation requires reference samples")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[str] = set()
    for sample in samples:
        sid, group = sample["id"], sample["group"]
        if not isinstance(sid, str) or not sid or sid in seen or group not in GROUPS:
            raise ValueError("invalid or duplicate sample label")
        seen.add(sid)
        reference = normalize(sample["reference"])
        predicted = normalize(sample["prediction"])
        if not reference:
            raise ValueError("empty reference")
        detail = {
            "id": sid,
            "chars": len(reference),
            "edits": edit_distance(reference, predicted),
            "exact": reference == predicted,
            "empty": not predicted.strip(),
        }
        grouped[group].append(detail)
        grouped["all"].append(detail)
    return {
        group: {
            "samples": len(rows),
            "reference_chars": sum(r["chars"] for r in rows),
            "cer": sum(r["edits"] for r in rows) / sum(r["chars"] for r in rows),
            "exact_match": sum(r["exact"] for r in rows) / len(rows),
            "empty_predictions": sum(r["empty"] for r in rows),
            "details": rows,
        }
        for group, rows in grouped.items()
    }
