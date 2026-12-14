"""Project-scoped visual retrieval from immutable source revisions."""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy.orm import Session

from ..adapters import visual_retrieval
from ..adapters.parsers import ParseError
from ..errors import DomainError
from ..storage.files import FileStore, LocalFileStore
from ..storage.models_data import Document, DocumentRevision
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
        rows, digest = visual_retrieval.scores_for(images, [question.strip()])
        ranked = visual_retrieval.rank(rows[0], 5)
    except (ParseError, OSError) as exc:
        raise DomainError(getattr(exc, "code", "VISUAL_FAILED"), str(exc), status_code=422) from exc
    return {
        "snapshot_id": sid,
        "model_sha256": digest,
        "candidate_count": len(images),
        "status": "experimental",
        "hits": [{**records[i], "similarity": rows[0][i]} for i in ranked],
    }
