"""Optional LangChain Runnable adapter for an already-built, local Studio search index."""

from __future__ import annotations

from importlib import import_module
from typing import Any

from ..domain.schemas import PipelineSpec
from ..runtime import engine


def retriever(
    spec: PipelineSpec, art: engine.Artifacts, embedders: engine.EmbedderFactory = engine.get_embedder
) -> Any:
    """No model/provider changes or external callbacks. Metadata keeps original chunk identity."""
    document = import_module("langchain_core.documents").Document
    runnable = import_module("langchain_core.runnables").RunnableLambda

    def retrieve(question: str) -> list[Any]:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question required")
        hits, _, _ = engine.run_online(spec, art, question, embedders)
        return [
            document(
                id=hit.chunk_id,
                page_content=art.corpus[hit.chunk_id].text,
                metadata={
                    **art.corpus[hit.chunk_id].meta,
                    "chunk_id": hit.chunk_id,
                    "rank": hit.rank,
                    "score": hit.score,
                    "score_type": hit.score_type.value,
                },
            )
            for hit in hits
        ]

    return runnable(retrieve)
