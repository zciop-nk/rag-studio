"""ST04·ST05·ST10: 로컬 상태 실측 및 고정 조건 회귀 검사."""

from __future__ import annotations

import importlib.metadata
import os
import platform
import shutil
import socket
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..errors import DomainError
from ..storage.db import Database
from ..storage.models_data import Job
from . import evaluations


def resources(root: Path) -> dict[str, Any]:
    ram = None
    if platform.system() == "Windows":
        import ctypes

        class Memory(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (k, ctypes.c_ulonglong) for k in ("total", "free", "page", "pagefree", "virtual", "vfree", "ext")
            ]

        m = Memory()
        m.length = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
            ram = int(m.total)
    else:
        sysconf = getattr(os, "sysconf", None)  # noqa: B009 — Windows에는 이 속성이 없다
        if sysconf is not None:
            with suppress(OSError, ValueError):
                measured = int(sysconf("SC_PHYS_PAGES") * sysconf("SC_PAGE_SIZE"))
                ram = measured if measured > 0 else None
    root.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(root)
    return {
        "cpu_threads": os.cpu_count(),
        "ram_bytes": ram,
        "gpu": None,
        "disk_free": disk.free,
        "concurrent_jobs": 1,
        "embedding_batch": 32,
        "memory_limit": None,
    }


def database(db: Database, check: bool = False) -> dict[str, Any]:
    with db.engine.connect() as c:
        c.execute(text("SELECT 1"))
        if db.dialect == "sqlite":
            wal = c.exec_driver_sql("PRAGMA journal_mode").scalar()
            integrity = c.exec_driver_sql("PRAGMA integrity_check").scalars().all() if check else None
            foreign_keys = c.exec_driver_sql("PRAGMA foreign_key_check").all() if check else None
            ok = integrity == ["ok"] and not foreign_keys if check else None
            vector = False
        else:
            wal = None
            vector = bool(c.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar())
            ok = None
    return {
        "dialect": db.dialect,
        "connected": True,
        "journal_mode": wal,
        "integrity_ok": ok,
        "vector_extension": vector,
        "vector_backend": "pgvector" if db.remote and vector else "numpy",
        "supported_backends": ["pgvector"] if db.remote and vector else ["numpy"],
    }


def diagnose(db: Database, root: Path, host: str, port: int) -> dict[str, Any]:
    checks = []
    root.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=root, prefix="진단-") as tmp:
            p = Path(tmp) / "쓰기.txt"
            p.write_text("확인", encoding="utf-8")
            ok = p.read_text(encoding="utf-8") == "확인"
    except OSError:
        ok = False
    checks.append({"label": "쓰기 권한·한글 경로", "ok": ok})
    try:
        data = database(db, True)
        checks.append({"label": "DB 연결", "ok": data["connected"]})
        checks.append({"label": "DB 무결성", "ok": data["integrity_ok"]})
        if db.dialect == "sqlite":
            checks.append({"label": "SQLite WAL", "ok": data["journal_mode"] == "wal"})
    except Exception:
        checks.append({"label": "DB 연결", "ok": False})
    try:
        with socket.create_connection((host, port), timeout=0.5):
            reachable = True
    except OSError:
        reachable = False
    checks.append({"label": "앱 포트 TCP 연결", "ok": reachable})
    versions = {}
    for name in ("rag-studio", "sqlalchemy", "onnxruntime", "huggingface-hub", "numpy"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {"checks": checks, "versions": versions, "python": platform.python_version()}


def regression(s: Session, pid: str, baseline_id: str, candidate_id: str) -> dict[str, Any]:
    a = evaluations.get_evaluation(s, pid, baseline_id)
    b = evaluations.get_evaluation(s, pid, candidate_id)

    def condition(e: Any) -> tuple[Any, ...]:
        return (
            e.dataset_id,
            e.split,
            e.snapshot_id,
            e.mode,
            e.k,
            e.metric_def_version,
            set(e.case_ids),
            set(e.metrics),
            e.limits,
            e.preflight.get("conditions", {}).get("judge"),
            e.preflight.get("conversation", {}),
            bool(e.preflight.get("conditions", {}).get("external")),
        )

    if condition(a) != condition(b) or not a.ended_at or not b.ended_at:
        raise DomainError("REGRESSION_CONDITIONS", "완료된 동일 조건 평가끼리만 비교할 수 있어요", status_code=409)
    for e in (a, b):
        job = s.get(Job, e.job_id) if e.job_id else None
        imported = e.target == "external:jsonl" and e.ended_at is not None and e.job_id is None
        if not imported and (not job or job.status != "succeeded"):
            raise DomainError("REGRESSION_INCOMPLETE", "성공적으로 완료된 평가가 필요해요", status_code=409)
    before = {r.case_id: r for r in evaluations.results_of(s, a.id)}
    after = {r.case_id: r for r in evaluations.results_of(s, b.id)}
    if set(before) != set(after) or set(before) != set(a.case_ids):
        raise DomainError("REGRESSION_INCOMPLETE", "문항 결과가 모두 있어야 비교할 수 있어요", status_code=409)
    worse = []
    compared = 0
    for cid in sorted(before):
        for key in sorted(
            set(a.metrics)
            & set(b.metrics)
            & {
                "recall",
                "hit",
                "precision",
                "mrr",
                "map",
                "ndcg",
                "abstention_accuracy",
                "citation_validity",
                "answer_exact_match",
                "answer_char_f1",
            }
        ):
            old, new = before[cid].values.get(key), after[cid].values.get(key)
            if not old or not new or old.get("value") is None or new.get("value") is None:
                continue
            if old.get("status") not in ("scored", "failed") or new.get("status") not in ("scored", "failed"):
                continue
            compared += 1
            if new["value"] < old["value"]:
                worse.append({"case_id": cid, "metric": key, "before": old["value"], "after": new["value"]})
    return {
        "baseline_id": a.id,
        "candidate_id": b.id,
        "compared": compared,
        "worse": worse,
        "status": "unmeasured" if not compared else "regression" if worse else "no_regression",
    }
