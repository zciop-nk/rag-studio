"""색인 산출물 읽기(rag_runtime): Studio와 내보낸 패키지가 같은 함수로 읽어 같은 검색 순위를 낸다(ADR 0011).

파일 이름 규칙: {노드ID}.bm25.json · {노드ID}.sparse.json · {노드ID}.dense.npz · corpus.json
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from typing import Any

from . import evidence_graph
from .bm25 import BM25Index
from .dense import index_from_bytes
from .engine import Artifacts, ChunkRecord
from .sparse import SparseIndex


def file_name(node: str, kind: str) -> str:
    return {
        "bm25": f"{node}.bm25.json",
        "sparse": f"{node}.sparse.json",
        "dense": f"{node}.dense.npz",
        "graph": f"{node}.graph.json",
    }[kind]


def load(
    read: Callable[[str], bytes], models: Sequence[dict[str, Any]], offline_hash: str, *, fingerprint: bool = False
) -> Artifacts:
    """read(파일 이름) → bytes. models = 색인 메타의 산출물 목록({node, kind, ...})."""
    art = Artifacts(offline_hash=offline_hash)
    digest = hashlib.sha256(offline_hash.encode())

    def read_file(name: str) -> bytes:
        raw = read(name)
        if fingerprint:
            digest.update(name.encode())
            digest.update(hashlib.sha256(raw).digest())
        return raw

    graph_data = {}
    for m in models:
        raw = read_file(file_name(m["node"], m["kind"]))
        if m["kind"] == "sparse":
            art.sparse[m["node"]] = SparseIndex.from_json(raw.decode("utf-8"))
        elif m["kind"] == "bm25":
            art.bm25[m["node"]] = BM25Index.from_json(raw.decode("utf-8"))
        elif m["kind"] == "graph":
            graph_data[m["node"]] = raw
        elif m["kind"] == "dense":
            art.dense[m["node"]] = index_from_bytes(raw)
        else:
            raise ValueError("unknown index artifact")
    corpus = json.loads(read_file("corpus.json"))
    art.corpus = {c["id"]: ChunkRecord(c["id"], c.get("text", ""), c.get("meta", {})) for c in corpus}
    for nid, raw in graph_data.items():
        art.graphs[nid] = evidence_graph.decode_edges(raw, art.corpus)
    if fingerprint:
        art.fingerprint = digest.hexdigest()
    return art
