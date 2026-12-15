"""Optional framework API for an exported search engine; no mandatory framework dependencies."""

from __future__ import annotations

import os
from collections.abc import Callable
from importlib import import_module
from typing import Any, TypedDict

Search = Callable[[str, list[str] | None], list[dict[str, Any]]]


def _guard() -> None:
    if any(
        os.environ.get(k, "").lower() in ("1", "true", "yes", "on")
        for k in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")
    ):
        raise ValueError("Disable external tracing before using private exported content")


def as_langchain(search: Search) -> Any:
    _guard()
    document = import_module("langchain_core.documents").Document
    runnable = import_module("langchain_core.runnables").RunnableLambda

    def retrieve(question: str) -> list[Any]:
        _guard()
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
            raise ValueError("question required")
        return [
            document(
                id=hit["chunk_id"],
                page_content=hit.get("text", ""),
                metadata={
                    **hit.get("meta", {}),
                    "chunk_id": hit["chunk_id"],
                    "rank": hit["rank"],
                    "score": hit["score"],
                },
            )
            for hit in search(question, None)
        ]

    return runnable(retrieve)


class SearchState(TypedDict, total=False):
    question: str
    history: list[str]
    candidates: list[dict[str, Any]]
    status: str


def as_langgraph(search: Search) -> Any:
    _guard()
    graph = import_module("langgraph.graph")

    def retrieve(state: SearchState) -> dict[str, Any]:
        _guard()
        question = state.get("question")
        history = state.get("history", [])
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
            raise ValueError("question required")
        if len(history) > 5 or any(not isinstance(q, str) or len(q) > 2000 for q in history):
            raise ValueError("invalid history")
        return {"candidates": search(question, history)}

    def decide(state: SearchState) -> dict[str, Any]:
        candidates = state.get("candidates")
        if candidates is None:
            raise ValueError("retrieval must run before evidence check")
        return {"status": "retrieved" if candidates else "no_evidence"}

    builder = graph.StateGraph(SearchState)
    builder.add_node("retrieve", retrieve)
    builder.add_node("check_evidence", decide)
    builder.add_edge(graph.START, "retrieve")
    builder.add_edge("retrieve", "check_evidence")
    builder.add_edge("check_evidence", graph.END)
    return builder.compile()
