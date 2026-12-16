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
from . import final_test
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
        mode = body.get("extraction_mode", "verbatim")
        if not isinstance(mode, str):
            raise ValueError("invalid extraction mode")
        graph = semantic_graph.extract(chunks) if mode == "verbatim" else semantic_graph.extract(chunks, mode=mode)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise DomainError("GRAPH_EXTRACTION_FAILED", "로컬 관계 추출에 실패했어요", status_code=422) from exc
    graph.update({"snapshot_id": sid, "snapshot_hash": snap.content_hash, "chunk_ids": ids})
    final_test.lock(s)
    previous = read(s, store, pid, sid) if body.get("append") is True else None
    if previous and previous["status"] != "not_built":
        if previous["model_digest"] != graph["model_digest"]:
            raise DomainError("GRAPH_MODEL_CHANGED", "모델이 달라요. 새 그래프를 만드세요", status_code=409)
        graph["chunk_ids"] = sorted(set(previous["chunk_ids"]) | set(ids))
        if len(graph["chunk_ids"]) > 128:
            raise DomainError("GRAPH_LIMIT", "최대 128개 청크까지 누적할 수 있어요", status_code=422)
        combined = {semantic_graph.edge_id(edge): edge for edge in graph["edges"]}
        combined.update({edge["id"]: edge for edge in previous["edges"]})
        graph["edges"] = list(combined.values())
    graph["sampled_chunks"] = len(graph["chunk_ids"])
    for edge in graph["edges"]:
        edge["id"] = semantic_graph.edge_id(edge)
    store.put(pid, f"semantic-graphs/{sid}.json", json.dumps(graph, ensure_ascii=False).encode())
    return graph


def read(s: Session, fs: FileStore | None, pid: str, sid: str, query: str | None = None) -> dict[str, Any]:
    store = _local(fs)
    snap = get_snapshot(s, pid, sid)
    path = f"semantic-graphs/{sid}.json"
    if not store.exists(pid, path):
        return {"snapshot_id": sid, "status": "not_built", "edges": []}
    try:
        raw = store.get(pid, path)
        if len(raw) > 8_000_000:
            raise ValueError("graph size")
        graph = json.loads(raw)
        if graph["snapshot_id"] != sid or graph["snapshot_hash"] != snap.content_hash:
            raise ValueError("snapshot mismatch")
        ids = graph["chunk_ids"]
        edges = graph["edges"]
        if (
            not isinstance(ids, list)
            or not 1 <= len(ids) <= 128
            or len(set(ids)) != len(ids)
            or not isinstance(edges, list)
            or len(edges) > 2560
        ):
            raise ValueError("invalid graph")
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
        chunks = {
            c.id: {k: getattr(c, k) for k in ("id", "document_id", "revision_id", "page", "char_start", "text")}
            for c in rows
            if hashlib.sha256(c.text.encode()).hexdigest() == c.content_hash
        }
        if set(chunks) != set(ids):
            raise ValueError("source mismatch")
        checked = []
        seen = set()
        for edge in edges:
            expected = semantic_graph.validate_edges([edge], chunks[edge["chunk_id"]])
            if not expected or any(edge.get(k) != v for k, v in expected[0].items() if k != "status"):
                raise ValueError("invalid source span")
            eid = semantic_graph.edge_id(expected[0])
            if edge.get("id", eid) != eid or eid in seen:
                raise ValueError("invalid edge identity")
            seen.add(eid)
            status = edge.get("status")
            if status not in ("unverified_draft", "reviewed", "rejected"):
                raise ValueError("invalid review")
            checked.append({**expected[0], "id": eid, "status": status})
        graph["edges"] = checked
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DomainError("GRAPH_STALE", "관계 그래프 또는 원문 무결성을 확인하세요", status_code=409) from exc
    if query is not None:
        return {**graph, "edges": semantic_graph.search(graph, query)}
    return graph


def review(s: Session, fs: FileStore | None, pid: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    store = _local(fs)
    final_test.lock(s)
    if body.get("confirmed") is not True or body.get("decision") not in ("reviewed", "rejected", "unverified_draft"):
        raise DomainError("GRAPH_CONFIRM", "관계 검토 결과를 확인하세요", status_code=422)
    graph = read(s, store, pid, sid)
    edge = next((e for e in graph["edges"] if e["id"] == body.get("edge_id")), None)
    if edge is None:
        raise DomainError("GRAPH_EDGE_MISSING", "관계가 바뀌었어요. 다시 불러오세요", status_code=409)
    edge["status"] = body["decision"]
    store.put(pid, f"semantic-graphs/{sid}.json", json.dumps(graph, ensure_ascii=False).encode())
    return graph
