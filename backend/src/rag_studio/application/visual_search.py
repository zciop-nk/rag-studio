"""Project-scoped visual retrieval from immutable source revisions."""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..adapters import image_vision, visual_retrieval
from ..adapters.parsers import ParseError
from ..errors import DomainError
from ..storage.files import FileStore, LocalFileStore
from ..storage.models_data import Chunk, Document, DocumentRevision
from . import query as query_svc
from .snapshots import get_snapshot


def search(s: Session, fs: FileStore, pid: str, body: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(fs, LocalFileStore) or body.get("confirm_local") is not True:
        raise DomainError("VISUAL_LOCAL_ONLY", "로컬 모드와 명시적 실행 동의가 필요해요", status_code=400)
    sid, question = body.get("snapshot_id"), body.get("question")
    if not isinstance(sid, str) or not isinstance(question, str) or not 1 <= len(question.strip()) <= 1000:
        raise DomainError("VALIDATION_ERROR", "스냅샷과 질문을 확인하세요", status_code=422)
    snap = get_snapshot(s, pid, sid)
    selected = body.get("revision_id")
    if selected is not None and selected not in snap.revision_ids:
        raise DomainError("VALIDATION_ERROR", "스냅샷 내 원본만 선택할 수 있어요", status_code=422)
    images: list[bytes] = []
    records = []
    try:
        for rid in snap.revision_ids:
            if selected is not None and rid != selected:
                continue
            rev = s.get(DocumentRevision, rid)
            if rev is None or rev.project_id != pid:
                raise DomainError("VISUAL_SOURCE_MISSING", "스냅샷 원본을 확인하세요", status_code=409)
            if rev.kind not in ("png", "jpg", "jpeg", "pdf"):
                continue
            if rev.size > 25 * 1024 * 1024 or len(images) >= visual_retrieval.MAX_IMAGES:
                raise ParseError("VISUAL_LIMIT", "원본은 25MB, 검색 대상은 총 20페이지까지 지원해요")
            doc = s.get(Document, rev.document_id)
            if doc is None or doc.project_id != pid:
                raise DomainError("VISUAL_SOURCE_MISSING", "스냅샷 원본을 확인하세요", status_code=409)
            raw = fs.get(pid, rev.storage_key.split("/", 2)[2])
            if hashlib.sha256(raw).hexdigest() != rev.sha256:
                raise ParseError("VISUAL_HASH_MISMATCH", "원본 해시가 일치하지 않아요")
            for page, image in enumerate(
                visual_retrieval.pages(raw, rev.kind, visual_retrieval.MAX_IMAGES - len(images)), 1
            ):
                images.append(image)
                records.append(
                    {
                        "document_id": doc.id,
                        "revision_id": rid,
                        "name": doc.name,
                        "page": page,
                        "source_sha256": rev.sha256,
                    }
                )
        if not images:
            raise ParseError("VISUAL_EMPTY", "검색할 이미지 또는 PDF가 없어요")
        cache_enabled = body.get("use_embedding_cache") is True
        rows, digest, cache_hit = visual_retrieval.scores_with_cache(
            images, [question.strip()], fs if cache_enabled else None, pid if cache_enabled else None
        )
        ranked = visual_retrieval.rank(rows[0], len(images))
    except (ParseError, OSError) as exc:
        raise DomainError(getattr(exc, "code", "VISUAL_FAILED"), str(exc), status_code=422) from exc
    visual_order = {(records[i]["revision_id"], records[i]["page"]): rank for rank, i in enumerate(ranked, 1)}
    text_order: dict[tuple[str, int], int] = {}
    fused = body.get("include_text_search") is True
    guarded = body.get("fusion_strategy") == "guarded_rrf"
    if fused:
        result = query_svc.run_query(s, fs, pid, question.strip(), mode="retrieve", snapshot_id=sid)
        stages = result["run"]["stages"]
        candidates = stages[-1]["candidates"] if stages else []
        ids = [candidate["chunk_id"] for candidate in candidates]
        chunks = {
            c.id: c
            for c in s.scalars(
                select(Chunk).where(
                    Chunk.project_id == pid,
                    Chunk.id.in_(ids),
                    Chunk.revision_id.in_(snap.revision_ids),
                    Chunk.config_hash == snap.chunk_config_hash,
                )
            )
        }
        for cid in ids:
            chunk = chunks.get(cid)
            if chunk is not None:
                page_key = (chunk.revision_id, chunk.page or 1)
                if page_key in visual_order and page_key not in text_order:
                    text_order[page_key] = len(text_order) + 1
    hits = fuse_pages(records, rows[0], visual_order, text_order, fused, guarded=guarded)
    return {
        "snapshot_id": sid,
        "model_sha256": digest,
        "candidate_count": len(images),
        "status": "experimental",
        "strategy": ("guarded_rrf" if guarded else "page_rrf") if fused else "visual",
        "text_matched_pages": len(text_order),
        "embedding_cache": {"enabled": cache_enabled, "hit": cache_hit},
        "hits": hits[:5],
    }


def fuse_pages(
    records: list[dict[str, Any]],
    scores: list[float],
    visual_order: dict[tuple[str, int], int],
    text_order: dict[tuple[str, int], int],
    fused: bool,
    *,
    guarded: bool = False,
) -> list[dict[str, Any]]:
    hits = []
    for record, similarity in zip(records, scores, strict=True):
        page_key = (record["revision_id"], record["page"])
        vrank = visual_order[page_key]
        trank = text_order.get(page_key)
        score = 1 / (60 + vrank) + (1 / (60 + trank) if trank is not None else 0)
        hits.append(
            {
                **record,
                "similarity": similarity,
                "visual_rank": vrank,
                "text_rank": trank,
                "fusion_score": score if fused else None,
            }
        )
    if fused:
        ranked = sorted(hits, key=lambda hit: (-hit["fusion_score"], hit["visual_rank"]))
        if guarded:
            # Preserve the visual top two; use fusion to select the remaining positions.
            protected = sorted(hits, key=lambda hit: hit["visual_rank"])[:2]
            keys = {(hit["revision_id"], hit["page"]) for hit in protected}
            return protected + [hit for hit in ranked if (hit["revision_id"], hit["page"]) not in keys]
        return ranked
    return sorted(hits, key=lambda hit: hit["visual_rank"])


def answer_page(s: Session, fs: FileStore, pid: str, body: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(fs, LocalFileStore) or body.get("confirm_local") is not True:
        raise DomainError("VISUAL_LOCAL_ONLY", "로컬 실행 동의가 필요해요", status_code=400)
    sid, rid, question, page = (body.get(k) for k in ("snapshot_id", "revision_id", "question", "page"))
    if (
        not isinstance(sid, str)
        or not isinstance(rid, str)
        or not isinstance(question, str)
        or not 1 <= len(question.strip()) <= 1000
        or type(page) is not int
        or not 1 <= page <= visual_retrieval.MAX_IMAGES
    ):
        raise DomainError("VALIDATION_ERROR", "질문과 원본 페이지를 확인하세요", status_code=422)
    snap = get_snapshot(s, pid, sid)
    rev = s.get(DocumentRevision, rid)
    if rev is None or rev.project_id != pid or rid not in snap.revision_ids:
        raise DomainError("VISUAL_SCOPE", "스냅샷의 원본만 선택하세요", status_code=404)
    if rev.kind not in ("pdf", "png", "jpg", "jpeg") or rev.size > 25 * 1024 * 1024:
        raise DomainError("VISUAL_LIMIT", "지원하는 원본을 선택하세요", status_code=422)
    try:
        raw = fs.get(pid, rev.storage_key.split("/", 2)[2])
        if hashlib.sha256(raw).hexdigest() != rev.sha256:
            raise ParseError("VISUAL_HASH_MISMATCH", "원본 해시가 일치하지 않아요")
        images = visual_retrieval.pages(raw, rev.kind, visual_retrieval.MAX_IMAGES)
        if page > len(images):
            raise ParseError("VISUAL_PAGE_INVALID", "원본에 해당 페이지가 없어요")
        image = images[page - 1]
        result = image_vision.ask(image, question.strip())
    except (ParseError, OSError) as exc:
        raise DomainError(getattr(exc, "code", "VISUAL_FAILED"), str(exc), status_code=422) from exc
    return {
        **result,
        "verified": False,
        "scope": "selected_page",
        "snapshot_id": sid,
        "evidence": {
            "revision_id": rid,
            "document_id": rev.document_id,
            "page": page,
            "source_sha256": rev.sha256,
            "render_sha256": hashlib.sha256(image).hexdigest(),
        },
    }
