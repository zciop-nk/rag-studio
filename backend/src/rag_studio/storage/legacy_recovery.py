"""Explicit recovery of the known 0011 stamp/schema mismatch on an isolated SQLite copy."""

from __future__ import annotations

import importlib
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect

from .db import make_engine
from .migrate import upgrade


def recover_0011_copy(source: Path) -> Path:
    """Never modify the original DB. Refuse ambiguous schema or missing usage history."""
    source = source.resolve()
    if not source.is_file():
        raise ValueError("기존 app.db 파일이 없어요")
    dest = source.with_name(f"{source.stem}.recovered-{uuid4().hex[:12]}.db")
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original,
        closing(sqlite3.connect(dest)) as copy,
    ):
        original.backup(copy)
    url = f"sqlite:///{dest.as_posix()}"
    engine = make_engine(url)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            tables = set(inspect(conn).get_table_names())
            if not {"alembic_version", "projects", "usage_records"}.issubset(tables):
                raise ValueError("지원하는 기존 스키마가 아니에요")
            versions = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalars().all()
            if versions != ["0011"] or tables.intersection({"budget_lock", "budget_reservations"}):
                raise ValueError("0011 예약 원장 전체 누락 상태만 복구할 수 있어요")
            if (
                conn.exec_driver_sql("SELECT COUNT(*) FROM usage_records").scalar_one()
                or conn.exec_driver_sql("SELECT COUNT(*) FROM projects WHERE budget_limit > 0").scalar_one()
            ):
                raise ValueError("사용량 기록 또는 유료 예산이 있어 원장을 추정 복구할 수 없어요")
            migration = importlib.import_module(".migrations.versions.0011_budget_reservations", __package__)
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
    finally:
        engine.dispose()
    upgrade(url)
    with closing(sqlite3.connect(dest)) as checked:
        if checked.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("복구 복사본 무결성 검사를 통과하지 못했어요")
        if checked.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("복구 복사본 참조 무결성 검사 실패")
    return dest
