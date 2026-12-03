"""ST11 운영 상태: 실측과 미측정을 구별하고 비밀값을 노출하지 않는다."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import time
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text

from ..secret_patterns import PATTERNS
from ..storage.db import AppSetting, Base, Database
from ..storage.files import BlobFileStore, FileStore
from .project_archive import encode, sha

OPS = "system"
MAX_BACKUP = 32 * 1024 * 1024
OMIT = {"owner_sessions", "auth_gate", "auth_events", "idempotency_keys"}


def warning(used: float | None, limit: float | None) -> str:
    if used is None or limit is None or limit <= 0:
        return "unmeasured"
    if used / limit >= 0.9:
        return "critical"
    return "caution" if used / limit >= 0.7 else "normal"


def measure(db: Database, files: FileStore | None) -> list[dict[str, Any]]:
    database_size = None
    blob_size = None
    if db.remote:
        try:
            with db.engine.connect() as c:
                database_size = int(c.execute(text("SELECT pg_database_size(current_database())")).scalar_one())
        except Exception:
            pass
        if isinstance(files, BlobFileStore):
            with suppress(Exception):
                blob_size = files.usage_bytes()
    measured_at = datetime.now(UTC).isoformat()
    return [
        {
            "metric": key,
            "used": used,
            "limit": limit,
            "unit": unit,
            "source": source if used is not None else None,
            "measured_at": measured_at if used is not None else None,
            "warning": warning(used, limit),
        }
        for key, used, limit, unit, source in (
            ("active_cpu", None, None, "seconds", "Vercel"),
            ("blob_storage", blob_size, 1_000_000_000 if db.remote else None, "bytes", "Blob 목록 합계(추정)"),
            ("database", database_size, None, "bytes", "pg_database_size(추정)"),
        )
    ]


def status(db: Database, store: FileStore | None) -> dict[str, Any]:
    last = None
    if db.remote and isinstance(store, BlobFileStore):
        try:
            if store.exists(OPS, "backups/latest.json"):
                last = json.loads(store.get(OPS, "backups/latest.json"))
        except Exception:
            pass
    return {
        "mode": "vercel" if db.remote else "local",
        "url": f"https://{os.environ['VERCEL_URL']}" if db.remote and os.environ.get("VERCEL_URL") else None,
        "protection": None,
        "blob_configured": isinstance(store, BlobFileStore),
        "backup": last,
        "job_backend": "tab_fallback" if db.remote else "local",
        "queue_verified": False,
    }


def dump(db: Database, store: FileStore) -> dict[str, Any]:
    # DB logical export of metadata (original source/index files already reside in private Blob).
    # Do not back up reusable owner sessions or login counters.
    # Advisory lock serializes cron invocations across serverless instances.
    with db.engine.connect().execution_options(isolation_level="REPEATABLE READ") as c, c.begin():
        c.execute(text("SELECT pg_advisory_xact_lock(73109416)"))
        current = datetime.now(UTC)
        stamp = current.strftime("%Y-%m-%d")
        rel = f"backups/{current.strftime('%Y-%m-%dT%H%M%S%fZ')}.json.gz"
        rows = {
            t.name: [dict(r) for r in c.execute(select(t).order_by(*t.primary_key.columns)).mappings()]
            for t in Base.metadata.sorted_tables
            if t.name not in OMIT
        }
        rows["app_settings"] = [
            r for r in rows.get("app_settings", []) if not str(r.get("section", "")).startswith("up_")
        ]
        raw = encode({"format": 1, "date": stamp, "tables": rows})
        if any(pattern.search(raw.decode()) for pattern in PATTERNS.values()):
            raise ValueError("백업에 비밀값 패턴이 포함되어 있어요")
        data = gzip.compress(raw, mtime=0)
        if len(data) > MAX_BACKUP:
            raise ValueError("백업 크기 상한 초과")
        # Only a verified generation may enter the retention list.
        previous = {}
        if store.exists(OPS, "backups/latest.json"):
            previous = json.loads(store.get(OPS, "backups/latest.json"))
        try:
            store.put(OPS, rel, data)
            if hashlib.sha256(store.get(OPS, rel)).hexdigest() != sha(data):
                raise ValueError("백업 해시 불일치")
        except Exception:
            with suppress(Exception):
                store.delete(OPS, rel)
            raise
        meta = {
            "date": stamp,
            "path": rel,
            "sha256": sha(data),
            "size": len(data),
            "kind": "logical_metadata",
            "restore_verified": False,
        }
        # Keep only previously verified generations in the retention manifest.
        known = previous.get("generations", [previous.get("path")])
        old_paths = [
            path
            for path in known
            if isinstance(path, str) and re.fullmatch(r"backups/[0-9TZ-]+\.json\.gz", path) and path != rel
        ]
        generations = [rel, *dict.fromkeys(old_paths)]
        meta["generations"] = generations[:3]
        # If publishing latest fails, do not prune older generations.
        store.put(OPS, "backups/latest.json", encode(meta))
        for old in generations[3:]:
            with suppress(Exception):
                store.delete(OPS, old)
        return meta


def clean_uploads(db: Database, store: FileStore, *, current: float | None = None) -> int:
    """만료된 임시 업로드만 정리한다. 유효한 서명 URL·완료 응답 재시도는 건드리지 않는다."""
    cutoff = time.time() if current is None else current
    count = 0
    with db.session() as s:
        records = list(
            s.scalars(select(AppSetting).where(AppSetting.section.like("up\\_%", escape="\\")).with_for_update())
        )
        for record in records:
            if not re.fullmatch(r"up_[a-f0-9]{32}", record.section):
                continue
            expiry = record.value.get("expires")
            if not isinstance(expiry, int) or expiry + 300 >= cutoff:
                continue
            rel = f"imports/{record.section}.rsproj"
            # 삭제 오류는 다음 크론에서 재시도할 수 있도록 DB 레코드를 보존한다.
            try:
                if store.exists(OPS, rel):
                    store.delete(OPS, rel)
            except Exception:
                continue
            # 완료 응답은 24시간 재시도를 허용하되 임시 파일은 이미 삭제한다.
            if not record.value.get("result") or expiry + 86400 < cutoff:
                s.delete(record)
            count += 1
    return count
