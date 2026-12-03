"""A01: 앱 소유자 인증. 플랫폼 보호 설정과 별개로 모든 원격 API를 차단한다."""

from __future__ import annotations

import hashlib
import hmac
import importlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from ..settings import Mode
from ..storage.db import AuthEvent, AuthGate, OwnerSession

ROOT = "/api/v1"
COOKIE = "__Host-rs-owner"
CSRF = "__Host-rs-csrf"
SAFE = {"GET", "HEAD", "OPTIONS"}
PUBLIC = {ROOT + "/auth/status", ROOT + "/auth/session"}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def now() -> datetime:
    return datetime.now(UTC)


def configured() -> bool:
    return os.environ.get("OWNER_PASSWORD_HASH", "").startswith("$argon2id$")


def verify(password: str) -> bool:
    # 원격 전용 추가 의존성은 별도 고정 파일에 설치. 없으면 인증 실패로 닫는다.
    try:
        module: Any = importlib.import_module("argon2")
        return bool(module.PasswordHasher().verify(os.environ["OWNER_PASSWORD_HASH"], password))
    except Exception:
        return False


def fail(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message, "retryable": False, "request_id": "auth"}},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin", "")
    try:
        url = urlsplit(origin)
        return (
            url.scheme == "https"
            and url.netloc == request.headers.get("host")
            and not (url.path or url.query or url.fragment or url.username or url.password)
        )
    except ValueError:
        return False


def mobile(request: Request) -> bool:
    agent = request.headers.get("user-agent", "").lower()
    return any(word in agent for word in ("mobile", "iphone", "android", "ipad")) or (
        request.headers.get("x-rag-read-only") == "1"
    )


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    remember: bool = False


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def gate(request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        if app.state.settings.mode != Mode.VERCEL or not (path == "/api" or path.startswith("/api/")):
            return await call_next(request)
        # 크론은 라우트에서 독립적인 CRON_SECRET을 검사한다.
        if path == ROOT + "/backups:cron":
            return await call_next(request)
        if path in PUBLIC:
            if request.method not in SAFE and not origin_ok(request):
                return fail(403, "ORIGIN", "같은 배포 주소에서 확인해 주세요")
            return await call_next(request)
        if not configured():
            return fail(503, "OWNER_NOT_CONFIGURED", "Vercel 환경 변수 OWNER_PASSWORD_HASH를 설정하세요")
        token = request.cookies.get(COOKIE, "")
        if not token:
            return fail(401, "AUTH_REQUIRED", "소유자 확인이 필요해요")
        with app.state.db.session() as s:
            row = s.get(OwnerSession, digest(token))
            if row is None or row.revoked_at is not None or aware(row.expires_at) <= now():
                return fail(401, "AUTH_REQUIRED", "기기 세션이 만료됐어요")
            if request.method not in SAFE:
                csrf = request.headers.get("x-csrf-token", "")
                if not origin_ok(request) or not csrf or not hmac.compare_digest(digest(csrf), row.csrf_digest):
                    return fail(403, "CSRF", "요청을 다시 확인해 주세요")
                if (mobile(request) or row.device == "휴대폰") and path != ROOT + "/auth/logout":
                    return fail(403, "MOBILE_READ_ONLY", "휴대폰에서는 결과와 이력만 읽을 수 있어요")
            request.state.owner_sid = row.id
            if now() - aware(row.last_seen) > timedelta(minutes=5):
                row.last_seen = now()
        return await call_next(request)

    @app.get(ROOT + "/auth/status")
    def status(request: Request) -> dict[str, Any]:
        remote = app.state.settings.mode == Mode.VERCEL
        valid = not remote
        read_only = remote and mobile(request)
        if remote and configured() and request.cookies.get(COOKIE):
            with app.state.db.session() as s:
                row = s.get(OwnerSession, digest(request.cookies[COOKIE]))
                valid = bool(row and row.revoked_at is None and aware(row.expires_at) > now())
                if valid and row is not None and row.device == "휴대폰":
                    read_only = True
        return {
            "data": {
                "mode": app.state.settings.mode.value,
                "authenticated": valid,
                "configured": configured() if remote else True,
                "read_only": read_only,
            }
        }

    @app.post(ROOT + "/auth/session")
    def login(body: Login, request: Request):
        if app.state.settings.mode != Mode.VERCEL:
            return fail(404, "NOT_FOUND", "로컬에서는 소유자 확인을 사용하지 않아요")
        if not configured():
            return fail(503, "OWNER_NOT_CONFIGURED", "OWNER_PASSWORD_HASH를 설정하세요")
        current = now()
        with app.state.db.session() as s:
            # UPDATE는 SQLite와 Postgres에서 모두 쓰기 잠금을 확보한다.
            s.execute(update(AuthGate).where(AuthGate.id == 1).values(failures=AuthGate.failures))
            lock = s.get(AuthGate, 1)
            assert lock is not None
            if lock.locked_until and aware(lock.locked_until) > current:
                return fail(423, "AUTH_LOCKED", "15분 잠금 상태예요. 잠금 시간이 지난 뒤 확인하세요")
            if lock.locked_until:
                lock.failures, lock.locked_until = 0, None
            if not verify(body.password):
                lock.failures += 1
                s.add(AuthEvent(kind="login_failed"))
                if lock.failures >= 5:
                    lock.locked_until = current + timedelta(minutes=15)
                    return fail(423, "AUTH_LOCKED", "5회 실패로 15분 잠겼어요")
                return fail(401, "AUTH_FAILED", "소유자 암호를 확인하세요")
            lock.failures, lock.locked_until = 0, None
            old = s.get(OwnerSession, digest(request.cookies.get(COOKIE, "")))
            if old:
                old.revoked_at = current
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            duration = timedelta(days=30) if body.remember else timedelta(hours=8)
            s.add(
                OwnerSession(
                    id=digest(token),
                    csrf_digest=digest(csrf),
                    device="휴대폰" if mobile(request) else "데스크톱",
                    expires_at=current + duration,
                )
            )
            s.add(AuthEvent(kind="login_success"))
        response = JSONResponse({"data": {"authenticated": True}}, headers={"Cache-Control": "no-store"})
        age = int(duration.total_seconds()) if body.remember else None
        response.set_cookie(COOKIE, token, max_age=age, secure=True, httponly=True, samesite="strict", path="/")
        response.set_cookie(CSRF, csrf, max_age=age, secure=True, httponly=False, samesite="strict", path="/")
        return response

    @app.get(ROOT + "/auth/sessions")
    def sessions(request: Request) -> dict[str, Any]:
        if app.state.settings.mode != Mode.VERCEL:
            return {"data": []}
        with app.state.db.session() as s:
            return {
                "data": [
                    {
                        "id": x.id,
                        "device": x.device,
                        "created_at": x.created_at,
                        "last_seen": x.last_seen,
                        "expires_at": x.expires_at,
                        "current": x.id == request.state.owner_sid,
                    }
                    for x in s.scalars(
                        select(OwnerSession)
                        .where(OwnerSession.revoked_at.is_(None), OwnerSession.expires_at > now())
                        .order_by(OwnerSession.last_seen.desc())
                    )
                ]
            }

    @app.get(ROOT + "/auth/events")
    def events() -> dict[str, Any]:
        if app.state.settings.mode != Mode.VERCEL:
            return {"data": []}
        with app.state.db.session() as s:
            return {
                "data": [
                    {"kind": x.kind, "created_at": x.created_at}
                    for x in s.scalars(select(AuthEvent).order_by(AuthEvent.id.desc()).limit(50))
                ]
            }

    @app.delete(ROOT + "/auth/sessions/{sid}")
    def revoke(sid: str):
        if app.state.settings.mode != Mode.VERCEL:
            return fail(404, "NOT_FOUND", "세션이 없어요")
        with app.state.db.session() as s:
            row = s.get(OwnerSession, sid)
            if row is None:
                return fail(404, "NOT_FOUND", "세션이 없어요")
            row.revoked_at = now()
            s.add(AuthEvent(kind="session_revoked"))
        return {"data": {"revoked": True}}

    @app.post(ROOT + "/auth/logout")
    def logout(request: Request):
        if app.state.settings.mode != Mode.VERCEL:
            return fail(404, "NOT_FOUND", "로컬에서는 로그아웃이 없어요")
        with app.state.db.session() as s:
            row = s.get(OwnerSession, request.state.owner_sid)
            if row:
                row.revoked_at = now()
            s.add(AuthEvent(kind="logout"))
        response = JSONResponse({"data": {"authenticated": False}})
        for name in (COOKIE, CSRF):
            response.delete_cookie(name, secure=True, httponly=name == COOKIE, samesite="strict", path="/")
        return response
