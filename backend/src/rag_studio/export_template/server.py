"""RAG Studio에서 내보낸 독립 실행 RAG 서버(검색).

Studio와 같은 PipelineSpec(spec.json)·같은 rag_runtime 코드(rag_studio/)·같은 색인(index/)을 쓰므로
같은 질문에 같은 검색 순위를 낸다. 실행 방법은 README.md를 보세요.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

from rag_studio.domain.schemas import PipelineSpec
from rag_studio.runtime import artifacts, engine
from rag_studio.runtime.cross_encoder import CrossEncoder, installed_cross, load_cross
from rag_studio.runtime.dense import Embedder, get_embedder

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "index"


@lru_cache(maxsize=1)
def _load() -> tuple[PipelineSpec, engine.Artifacts, dict[str, Any]]:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    spec = PipelineSpec.model_validate_json((ROOT / "spec.json").read_text(encoding="utf-8"))
    idx = manifest["index"]
    art = artifacts.load(lambda name: (INDEX / name).read_bytes(), idx["models"], idx["offline_hash"])
    return spec, art, manifest


@lru_cache(maxsize=4)
def _embedder(name: str) -> Embedder:
    return get_embedder(name)


@lru_cache(maxsize=1)
def _cross() -> CrossEncoder:
    _, _, manifest = _load()
    if installed_cross(ROOT / "models") != manifest.get("cross_model"):
        raise ValueError("Cross-Encoder model does not match export manifest")
    return load_cross(ROOT / "models")


def search(question: str, history: list[str] | None = None) -> list[dict[str, Any]]:
    """질문 → 최종 검색 후보(순위대로). 원문을 포함한 패키지면 청크 글도 돌려준다."""
    spec, art, _ = _load()
    cands, _stages, _notes = engine.run_online(spec, art, question, _embedder, history=history, cross_encoder=_cross)
    out = []
    for c in cands:
        rec = art.corpus.get(c.chunk_id)
        item: dict[str, Any] = {
            "rank": c.rank,
            "chunk_id": c.chunk_id,
            "score": c.score,
            "meta": rec.meta if rec else {},
        }
        if rec and rec.text:
            item["text"] = rec.text
        out.append(item)
    return out


app = FastAPI(title="RAG Studio 내보내기 — 검색 서버")


class Query(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[Annotated[str, Field(min_length=1, max_length=2000)]] = Field(default_factory=list, max_length=5)


@app.get("/health")
def health() -> dict[str, Any]:
    spec, art, manifest = _load()
    return {"ok": True, "config_hash": manifest["spec"]["config_hash"], "chunks": len(art.corpus)}


@app.post("/query")
def query(q: Query) -> dict[str, Any]:
    return {"question": q.question, "candidates": search(q.question, q.history)}
