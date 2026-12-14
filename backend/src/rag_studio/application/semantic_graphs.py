"""Explicit snapshot-scoped semantic draft graph storage."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import DomainError
from ..runtime import semantic_graph
from ..storage.files import FileStore, LocalFileStore
from ..storage.models_data import Chunk
from .snapshots import get_snapshot


def _local(fs: FileStore | None) -> LocalFileStore:
    if not isinstance(fs, LocalFileStore):
        raise DomainError("GRAPH_LOCAL_ONLY", "로컬 모드에서만 지원해요", status_code=400)
    return fs


def build(s: Session, fs: FileStore | None, pid: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    store = _local(fs)
    snap = get_snapshot(s, pid, sid)
    if body.get("confirm_local") is not True:
        raise DomainError("GRAPH_CONFIRM", "로컬 모델 실행에 동의해 주세요", status_code=400)
    ids = body.get("chunk_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 8 or not all(isinstance(i, str) for i in ids):
        raise DomainError("VALIDATION_ERROR", "청크를 1~8개 선택하세요", status_code=422)
    rows = list(
        s.scalars(
            select(Chunk).where(
                Chunk.project_id == pid,
                Chunk.id.in_(ids),
                Chunk.revision_id.in_(snap.revision_ids),
                Chunk.config_hash == snap.chunk_config_hash,
            )
        )
    )
    if len(rows) != len(set(ids)) or len(set(ids)) != len(ids):
        raise DomainError("GRAPH_SCOPE", "스냅샷에 속한 서로 다른 청크만 선택하세요", status_code=422)
    if any(len(c.text) > 4000 or hashlib.sha256(c.text.encode()).hexdigest() != c.content_hash for c in rows):
        raise DomainError("GRAPH_SOURCE_INVALID", "청크 크기 또는 원문 해시를 확인하세요", status_code=422)
    chunks = [
        {k: getattr(c, k) for k in ("id", "document_id", "revision_id", "page", "char_start", "text")}
        for c in sorted(rows, key=lambda c: c.id)
    ]
    try:
        graph = semantic_graph.extract(chunks)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise DomainError("GRAPH_EXTRACTION_FAILED", "로컬 관계 추출에 실패했어요", status_code=422) from exc
    graph.update({"snapshot_id": sid, "snapshot_hash": snap.content_hash, "chunk_ids": ids})
    store.put(pid, f"semantic-graphs/{sid}.json", json.dumps(graph, ensure_ascii=False).encode())
    return graph


def read(s: Session, fs: FileStore | None, pid: str, sid: str, query: str | None = None) -> dict[str, Any]:
    store = _local(fs)
    snap = get_snapshot(s, pid, sid)
    path = f"semantic-graphs/{sid}.json"
    if not store.exists(pid, path):
        return {"snapshot_id": sid, "status": "not_built", "edges": []}
    graph = json.loads(store.get(pid, path))
    if graph.get("snapshot_hash") != snap.content_hash:
        raise DomainError("GRAPH_STALE", "스냅샷이 일치하지 않아요", status_code=409)
    if query is not None:
        return {**graph, "edges": semantic_graph.search(graph, query)}
    return graph
