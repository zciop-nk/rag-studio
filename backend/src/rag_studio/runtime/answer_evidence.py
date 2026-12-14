"""Shared legacy generation evidence selection for Studio and portable packages."""

from __future__ import annotations

from typing import Any

from ..domain.schemas import Candidate
from . import engine
from . import generate as gen


def collect(
    cands: list[Candidate], art: engine.Artifacts, notes: list[dict[str, Any]], k: int
) -> list[gen.EvidenceItem]:
    ctx = {g["chunk_id"]: g["context"] for n in notes if n["kind"] == "expansions" for g in n["groups"]}
    out = []
    for c in cands[:k]:
        ids = ctx.get(c.chunk_id, [c.chunk_id])
        out.append(gen.EvidenceItem(c.chunk_id, "\n".join(art.corpus[i].text for i in ids if i in art.corpus)))
    return out
