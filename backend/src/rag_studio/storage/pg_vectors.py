"""pgvector 어댑터: 저장된 L2 벡터의 내적. 원격 색인만 이 경로를 사용한다."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..runtime.dense import Embedder, VectorIndex, index_from_bytes
from .db import Database
from .files import FileStore


def vector(values: np.ndarray) -> str:
    if not np.isfinite(values).all():
        raise ValueError("비정상 벡터")
    return json.dumps(values.astype(float).tolist(), separators=(",", ":"), allow_nan=False)


def populate(s: Session, store: FileStore, pid: str, index_id: str, models: list[dict[str, Any]]) -> None:
    if s.bind is None or s.bind.dialect.name != "postgresql":
        raise ValueError("pgvector requires Postgres")
    s.execute(text("DELETE FROM rag_vectors WHERE project_id=:p AND index_id=:i"), {"p": pid, "i": index_id})
    for model in models:
        if model["kind"] != "dense":
            continue
        node = model["node"]
        idx = index_from_bytes(store.get(pid, f"indexes/{index_id}/{node}.dense.npz"))
        if len(idx.ids) != len(idx.matrix) or idx.dim != idx.matrix.shape[1]:
            raise ValueError("벡터 차원 불일치")
        rows = [
            {"p": pid, "i": index_id, "n": node, "c": cid, "o": seq, "v": vector(row)}
            for seq, (cid, row) in enumerate(zip(idx.ids, idx.matrix, strict=True))
        ]
        if rows:
            s.execute(
                text(
                    "INSERT INTO rag_vectors(project_id,index_id,node_id,chunk_id,ordinal,embedding) "
                    "VALUES(:p,:i,:n,:c,:o,CAST(:v AS vector))"
                ),
                rows,
            )


@dataclass
class RemoteIndex(VectorIndex):
    db: Database
    pid: str
    index_id: str
    node: str

    @classmethod
    def from_index(cls, index: VectorIndex, db: Database, pid: str, index_id: str, node: str) -> RemoteIndex:
        return cls(index.model_id, index.revision, index.dim, index.ids, index.matrix, db, pid, index_id, node)

    def search(
        self, query: str, embedder: Embedder, k: int = 10, allowed: set[str] | None = None
    ) -> list[tuple[str, float]]:
        self.check(embedder)
        if not self.ids or allowed == set():
            return []
        q = vector(embedder.embed([query], kind="query")[0])
        with self.db.session() as s:
            rows = s.execute(
                text(
                    "SELECT chunk_id, -(embedding <#> CAST(:q AS vector)) AS score "
                    "FROM rag_vectors WHERE project_id=:p AND index_id=:i AND node_id=:n "
                    "ORDER BY embedding <#> CAST(:q AS vector), ordinal"
                ),
                {"p": self.pid, "i": self.index_id, "n": self.node, "q": q},
            ).all()
        if len(rows) != len(self.ids) or {r[0] for r in rows} != set(self.ids):
            raise ValueError("pgvector 색인 불완전 — 가져오기 또는 재색인이 필요해요")
        return [(str(cid), float(score)) for cid, score in rows if allowed is None or cid in allowed][:k]
