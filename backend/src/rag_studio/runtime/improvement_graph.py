"""한 가지 검색 구성 개입의 후보를 생성한다. 품질 향상은 실제 DEV로 검증해야 한다."""

from __future__ import annotations

import copy
from typing import Any

from ..domain.schemas import PipelineSpec
from .nodes import REGISTRY, validate_spec


def variants(raw: dict[str, Any], k: int) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    ids = {n["id"] for n in raw["nodes"]}
    types = {n["type"] for n in raw["nodes"]}
    query = next(n["id"] for n in raw["nodes"] if n["type"] == "query.input")

    def offer(label: str, spec: dict[str, Any]) -> None:
        if not validate_spec(PipelineSpec.model_validate(spec)):
            result.append({"label": label, "spec": spec})

    def identifier(base: str) -> str:
        i = 1
        while f"improve_{base}_{i}" in ids:
            i += 1
        return f"improve_{base}_{i}"

    for kind, label, params in (
        ("query.expand", "질의 확장 추가", {"max_queries": 2}),
        ("query.decompose", "질문 분해 추가", {"max_queries": 3}),
        ("query.context", "대화 맥락 추가", {"max_turns": 3}),
    ):
        if kind in types:
            continue
        spec = copy.deepcopy(raw)
        nid = identifier(kind.split(".")[1])
        spec["nodes"].append({"id": nid, "type": kind, "params": params})
        spec["edges"] = [[nid if a == query else a, b] for a, b in spec["edges"]]
        spec["edges"].append([query, nid])
        spec["lanes"]["online"].insert(spec["lanes"]["online"].index(query) + 1, nid)
        offer(label, spec)

    for n in raw["nodes"]:
        if n["type"] == "retrieve.bm25":
            spec = copy.deepcopy(raw)
            target = next(v for v in spec["nodes"] if v["id"] == n["id"])
            target["type"] = "retrieve.adaptive"
            offer("적응형 BM25로 교체", spec)
            correction = copy.deepcopy(raw)
            target = next(v for v in correction["nodes"] if v["id"] == n["id"])
            target["type"] = "retrieve.corrective"
            offer("근거 커버리지 기반 재검색", correction)
            break

    answer = next((n for n in raw["nodes"] if n["type"].startswith("answer.")), None)
    candidates = {n["id"] for n in raw["nodes"] if REGISTRY[n["type"]].output == "candidates"}
    if answer:
        last = [a for a, b in raw["edges"] if b == answer["id"] and a in candidates]
        qsrc = next(a for a, b in raw["edges"] if b == answer["id"] and a not in candidates)
    else:
        last = [a for a in candidates if not any(a == src for src, _ in raw["edges"])]
        qsrc = query
    if len(last) == 1:
        for kind, label, params in (
            ("rerank.lexical", "핵심어 재순위 추가", {"top": min(100, max(k, 10))}),
            ("expand.parent", "인접 청크 문맥 확장 추가", {"window": 1}),
        ):
            if kind in types:
                continue
            spec = copy.deepcopy(raw)
            nid = identifier(kind.split(".")[0])
            spec["nodes"].append({"id": nid, "type": kind, "params": params})
            spec["edges"] = [[nid if a == last[0] else a, b] for a, b in spec["edges"]]
            spec["edges"].append([last[0], nid])
            if kind == "rerank.lexical":
                spec["edges"].append([qsrc, nid])
            spec["lanes"]["online"].append(nid)
            offer(label, spec)
    return result
