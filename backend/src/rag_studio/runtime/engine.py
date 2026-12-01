"""파이프라인 실행기(rag_runtime). Studio와 내보내기 패키지가 같은 코드로 같은 결과를 낸다.

- 오프라인 레인: 코퍼스(청크) → 색인 산출물(BM25 JSON, 벡터) — offline config hash로 식별
- 온라인 레인: 질문 → 위상 정렬 순서로 노드 실행 → 단계별 Trace(이름·지연·후보) → 마지막 후보
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..domain.schemas import Candidate, PipelineSpec, ScoreType, Stage
from . import filters
from .bm25 import BM25Index
from .dense import Embedder, VectorIndex, get_embedder
from .fusion import rrf
from .nodes import REGISTRY, SpecError, params_of, validate_spec
from .tokenize import get_tokenizer


@dataclass(frozen=True)
class ChunkRecord:
    id: str
    text: str
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Artifacts:
    """오프라인 레인 결과. 노드 ID → 산출물."""

    offline_hash: str
    bm25: dict[str, BM25Index] = field(default_factory=dict)
    dense: dict[str, VectorIndex] = field(default_factory=dict)
    corpus: dict[str, ChunkRecord] = field(default_factory=dict)


EmbedderFactory = Callable[[str], Embedder]


def _check(spec: PipelineSpec) -> None:
    issues = validate_spec(spec)
    if issues:
        raise SpecError(issues)


def build_offline(
    spec: PipelineSpec,
    corpus: Sequence[ChunkRecord],
    embedders: EmbedderFactory = get_embedder,
    progress: Callable[[str], None] | None = None,
) -> Artifacts:
    _check(spec)
    art = new_artifacts(spec, corpus)
    for nid in offline_order(spec):
        build_node(spec, nid, art, embedders)
        if progress:
            progress(nid)
    return art


def new_artifacts(spec: PipelineSpec, corpus: Sequence[ChunkRecord]) -> Artifacts:
    return Artifacts(offline_hash=spec.config_hash("offline"), corpus={c.id: c for c in corpus})


def offline_order(spec: PipelineSpec) -> list[str]:
    return [n for n in spec.topological_order() if n in spec.lanes.offline]


def build_node(spec: PipelineSpec, nid: str, art: Artifacts, embedders: EmbedderFactory = get_embedder) -> None:
    """구축 레인 노드 하나를 실행(색인 Job이 노드마다 진행·취소를 기록하도록 나눔)."""
    node = next(n for n in spec.nodes if n.id == nid)
    p: Any = params_of(spec, nid)
    ids, texts = list(art.corpus), [c.text for c in art.corpus.values()]
    if node.type == "index.bm25":
        art.bm25[nid] = BM25Index.build(ids, texts, get_tokenizer(p.tokenizer), p.k1, p.b)
    elif node.type == "index.dense":
        art.dense[nid] = VectorIndex.build(ids, texts, embedders(p.embedder))


def _producer(spec: PipelineSpec, node_id: str, port: str) -> list[str]:
    return [
        a
        for a, b in spec.edges
        if b == node_id and REGISTRY[next(n for n in spec.nodes if n.id == a).type].output == port
    ]


def run_online(
    spec: PipelineSpec, art: Artifacts, question: str, embedders: EmbedderFactory = get_embedder
) -> tuple[list[Candidate], list[Stage], list[dict[str, Any]]]:
    """질문 하나를 실행. 반환: (최종 후보, 단계 Trace, 필터 탈락 기록)."""
    _check(spec)
    if spec.config_hash("offline") != art.offline_hash:
        raise SpecError(
            [
                {
                    "node": None,
                    "code": "INDEX_STALE",
                    "message": "구축 레인 설정이 색인과 달라요 — 재색인해야 실행할 수 있어요",
                }
            ]
        )
    results: dict[str, list[tuple[str, float]]] = {}
    stype: dict[str, ScoreType] = {}
    stages: list[Stage] = []
    dropped_all: list[dict[str, Any]] = []
    for nid in spec.topological_order():
        if nid not in spec.lanes.online:
            continue
        node = next(n for n in spec.nodes if n.id == nid)
        p: Any = params_of(spec, nid)
        t0 = time.perf_counter()
        if node.type == "query.input":
            continue
        if node.type == "retrieve.bm25":
            src = _producer(spec, nid, "bm25_index")[0]
            results[nid] = art.bm25[src].search(question, k=p.k)
            stype[nid] = ScoreType.BM25
        elif node.type == "retrieve.dense":
            src = _producer(spec, nid, "dense_index")[0]
            vi = art.dense[src]
            results[nid] = vi.search(question, embedders(_dense_param(spec, src)), k=p.k)
            stype[nid] = ScoreType.COSINE
        elif node.type == "fuse.rrf":
            ins = _producer(spec, nid, "candidates")
            results[nid] = rrf([[d for d, _ in results[i]] for i in ins], k=p.k)[: p.top]
            stype[nid] = ScoreType.RRF
        elif node.type == "filter.meta":
            src = _producer(spec, nid, "candidates")[0]
            meta = {c: art.corpus[c].meta for c, _ in results[src] if c in art.corpus}
            kept, dropped = filters.apply([c for c, _ in results[src]], meta, p.expr)
            keep = set(kept)
            results[nid] = [(c, s) for c, s in results[src] if c in keep]
            stype[nid] = stype[src]
            dropped_all += [{**d, "stage": nid} for d in dropped]
        ms = (time.perf_counter() - t0) * 1000
        stages.append(
            Stage(
                name=f"{nid}:{node.type}",
                latency_ms=round(ms, 3),
                candidates=[
                    Candidate(chunk_id=c, rank=r, score=s, score_type=stype[nid])
                    for r, (c, s) in enumerate(results[nid], 1)
                ],
            )
        )
    last = stages[-1].candidates if stages else []
    return list(last), stages, dropped_all


def _dense_param(spec: PipelineSpec, index_node: str) -> str:
    return params_of(spec, index_node).embedder  # type: ignore[attr-defined]
