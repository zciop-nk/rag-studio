"""Vercel 운영 API. 계정 연결은 소유자가 직접 수행한다."""

from __future__ import annotations

import hmac
import os
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..application import deployment, remote_jobs
from ..errors import DomainError
from ..settings import Mode
from ..storage.files import BlobFileStore
from .deps import db_session

router = APIRouter(prefix="/api/v1", tags=["deployment"])
DB = Annotated[Session, Depends(db_session, scope="function")]


def remote_store(request: Request) -> BlobFileStore:
    if request.app.state.settings.mode != Mode.VERCEL:
        raise DomainError("REMOTE_ONLY", "Vercel 모드에서만 지원해요", status_code=404)
    fs = request.app.state.files
    if not isinstance(fs, BlobFileStore):
        raise DomainError("STORAGE_NOT_CONFIGURED", "Private Blob을 연결하세요", status_code=503)
    return fs


@router.get("/settings/deploy")
def deploy(request: Request) -> dict[str, Any]:
    return {"data": deployment.status(request.app.state.db, request.app.state.files)}


@router.get("/usage/platform")
def platform_usage(request: Request) -> dict[str, Any]:
    return {"data": deployment.measure(request.app.state.db, request.app.state.files)}


@router.api_route("/backups:cron", methods=["GET", "POST"])
def cron(request: Request) -> dict[str, Any]:
    secret = os.environ.get("CRON_SECRET")
    provided = request.headers.get("authorization", "")
    if not secret or not hmac.compare_digest(provided, f"Bearer {secret}"):
        raise DomainError("CRON_AUTH", "크론 인증이 필요해요", status_code=401)
    fs = remote_store(request)
    return {"data": deployment.dump(request.app.state.db, fs)}


@router.get("/remote/jobs/pending")
def pending(request: Request, s: DB) -> dict[str, Any]:
    remote_store(request)
    return {"data": remote_jobs.pending(s)}


@router.post("/remote/jobs/{jid}:advance")
def advance(jid: str, request: Request) -> dict[str, Any]:
    fs = remote_store(request)
    return {"data": remote_jobs.advance(request.app.state.db, fs, jid)}
