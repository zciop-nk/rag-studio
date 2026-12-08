import sqlite3
from pathlib import Path

import pytest
from alembic import command

from rag_studio.storage.legacy_recovery import recover_0011_copy
from rag_studio.storage.migrate import alembic_config, upgrade


def old_db(tmp_path: Path) -> Path:
    source = tmp_path / "app.db"
    url = f"sqlite:///{source.as_posix()}"
    upgrade(url, "0010")
    command.stamp(alembic_config(url), "0011")
    with sqlite3.connect(source) as conn:
        conn.execute(
            "INSERT INTO projects (id, name, language, status, schema_version, created_at, updated_at) "
            "VALUES ('p', 'old data', 'ko', 'active', 1, '2026-01-01', '2026-01-01')"
        )
    return source


def test_recovery_preserves_original_and_upgrades_copy(tmp_path: Path):
    source = old_db(tmp_path)
    dest = recover_0011_copy(source)
    assert source != dest
    with sqlite3.connect(source) as original, sqlite3.connect(dest) as copy:
        assert original.execute("SELECT version_num FROM alembic_version").fetchone() == ("0011",)
        assert original.execute(
            "SELECT name FROM sqlite_master WHERE name='budget_reservations'"
        ).fetchone() is None
        assert copy.execute("SELECT name FROM projects WHERE id='p'").fetchone() == ("old data",)
        assert "evaluation_id" in {r[1] for r in copy.execute("PRAGMA table_info(budget_reservations)")}
        assert copy.execute("SELECT id FROM budget_lock").fetchall() == [(1,)]


def test_recovery_refuses_paid_budget(tmp_path: Path):
    source = old_db(tmp_path)
    with sqlite3.connect(source) as conn:
        conn.execute("UPDATE projects SET budget_limit=1000")
    with pytest.raises(ValueError, match="유료 예산"):
        recover_0011_copy(source)
    with sqlite3.connect(source) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0011",)
