"""Vercel 운영 API. 계정 연결은 소유자가 직접 수행한다."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..application import deployment, project_archive, remote_jobs
from ..errors import DomainError
from ..settings import Mode
from ..storage.db import AppSetting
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
    result = deployment.dump(request.app.state.db, fs)
    result["expired_uploads_cleaned"] = deployment.clean_uploads(request.app.state.db, fs)
    return {"data": result}


@router.get("/remote/jobs/pending")
def pending(request: Request, s: DB) -> dict[str, Any]:
    remote_store(request)
    return {"data": remote_jobs.pending(s)}


@router.post("/remote/jobs/{jid}:advance")
def advance(jid: str, request: Request) -> dict[str, Any]:
    fs = remote_store(request)
    return {"data": remote_jobs.advance(request.app.state.db, fs, jid)}


class UploadRequest(BaseModel):
    size: int = Field(gt=0, le=32 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.post("/remote/import/slot")
def upload_slot(body: UploadRequest, request: Request, s: DB) -> dict[str, Any]:
    remote_store(request)
    secret = os.environ.get("UPLOAD_SIGNING_SECRET", "")
    if len(secret) < 32:
        raise DomainError("UPLOAD_NOT_CONFIGURED", "업로드 서명 설정이 필요해요", status_code=503)
    ticket = "up_" + secrets.token_hex(16)
    expires = int(time.time()) + 300
    pathname = f"projects/system/imports/{ticket}.rsproj"
    data = {"ticket": ticket, "pathname": pathname, "size": body.size, "sha256": body.sha256, "expires": expires}
    s.add(AppSetting(section=ticket, value={**data, "owner": request.state.owner_sid}))
    payload = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return {"data": {"ticket": ticket, "grant": f"{payload}.{signature}"}}


@router.post("/remote/import/{ticket}:finish")
def finish_upload(ticket: str, request: Request, s: DB) -> dict[str, Any]:
    fs = remote_store(request)
    if not re.fullmatch(r"up_[a-f0-9]{32}", ticket):
        raise DomainError("UPLOAD_INVALID", "업로드 요청을 확인해 주세요", status_code=404)
    record = s.scalar(select(AppSetting).where(AppSetting.section == ticket).with_for_update())
    if record is None or record.value.get("owner") != request.state.owner_sid:
        raise DomainError("UPLOAD_INVALID", "업로드 요청을 확인해 주세요", status_code=404)
    data = record.value
    if data.get("result"):
        return {"data": data["result"]}
    if data["expires"] + 300 < time.time():
        raise DomainError("UPLOAD_EXPIRED", "업로드 시간이 만료됐어요", status_code=409)
    rel = f"imports/{ticket}.rsproj"
    try:
        raw = fs.get("system", rel)
    except FileNotFoundError as exc:
        raise DomainError("UPLOAD_MISSING", "업로드 파일이 없어요", status_code=409) from exc
    if len(raw) != data["size"] or hashlib.sha256(raw).hexdigest() != data["sha256"]:
        raise DomainError("UPLOAD_INTEGRITY", "파일 크기 또는 해시가 다릅니다", status_code=422)
    result = project_archive.import_project(request.app.state.db, fs, raw, session=s)
    record.value = {**data, "result": result}
    return {"data": result}
