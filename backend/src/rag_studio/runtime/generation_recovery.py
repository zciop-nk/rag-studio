"""Conservative one-shot response recovery policy (experimental; no runtime activation)."""

from __future__ import annotations

from typing import Any


def replay(original: dict[str, Any], retry: dict[str, Any]) -> dict[str, Any]:
    """Replay actual paired calls. No gold or metric is used to choose a response."""
    for key in ("id", "cohort", "ranked", "evidence"):
        if original[key] != retry[key]:
            raise ValueError(f"paired condition differs: {key}")
    attempted = original["status"] == "error" and original["error"] == "CITATION_MISSING"
    accepted = attempted and retry["status"] == "answered" and bool(retry["answer"]) and not retry["error"]
    result = dict(retry if accepted else original)
    result["retry_attempted"] = attempted
    result["retry_accepted"] = accepted
    result["ms"] = original["ms"] + (retry["ms"] if attempted else 0)
    result["tokens"] = (
        [
            a + b if a is not None and b is not None else None
            for a, b in zip(original["tokens"], retry["tokens"], strict=True)
        ]
        if attempted
        else original["tokens"]
    )
    return result
