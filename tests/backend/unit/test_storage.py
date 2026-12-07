"""저장 어댑터: 설정·마이그레이션·DB 왕복(SQLite·Postgres)·파일 격리."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import inspect, select

from rag_studio.settings import Mode, Settings
from rag_studio.storage.db import AppSetting, Database, Project
from rag_studio.storage.files import (
    BlobFileStore,
    LocalFileStore,
    NotConfiguredError,
    PathEscapeError,
    project_key,
)

# ---------------------------------------------------------------- 설정


def test_settings_defaults(tmp_path: Path):
    s = Settings(data_dir=tmp_path)
    assert s.host == "127.0.0.1" and s.port == 8765
    assert s.database_url == f"sqlite:///{(tmp_path / 'app.db').as_posix()}"


def test_local_mode_rejects_public_bind(tmp_path: Path):
    with pytest.raises(ValueError, match="127.0.0.1"):
        Settings(data_dir=tmp_path, host="0.0.0.0")


def test_vercel_mode_requires_postgres(tmp_path: Path):
    with pytest.raises(ValueError, match="Postgres"):
        Settings(mode=Mode.VERCEL, data_dir=tmp_path, host="0.0.0.0")
    ok = Settings(mode=Mode.VERCEL, data_dir=tmp_path, host="0.0.0.0", database_url="postgresql://u@h/db")
    assert not ok.is_sqlite


# ---------------------------------------------------------------- DB (같은 테스트를 SQLite·Postgres에서)


def test_migration_creates_and_drops_tables(db_url: str):
    from rag_studio.storage.migrate import downgrade, upgrade

    upgrade(db_url)
    db = Database(db_url)
    assert {"projects", "app_settings", "alembic_version"} <= set(inspect(db.engine).get_table_names())
    downgrade(db_url)
    assert "projects" not in inspect(db.engine).get_table_names()
    db.engine.dispose()


def test_db_roundtrip_korean_and_json(migrated_url: str):
    db = Database(migrated_url)
    with db.session() as s:
        s.add(Project(id="prj_a", name="한국어 규정 문서 — 테스트"))
        s.add(AppSetting(section="budget", value={"app_limit": 0, "currency": "KRW", "메모": "기본 0원"}))
    with db.session() as s:
        p = s.scalars(select(Project).where(Project.id == "prj_a")).one()
        assert p.name == "한국어 규정 문서 — 테스트" and p.status == "active" and p.schema_version == 1
        assert p.created_at is not None
        st = s.get(AppSetting, "budget")
        assert st is not None and st.value["메모"] == "기본 0원"
    db.engine.dispose()


def test_sqlite_uses_wal(tmp_path: Path):
    db = Database(f"sqlite:///{(tmp_path / 'w.db').as_posix()}")
    with db.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
    db.engine.dispose()


# ---------------------------------------------------------------- 파일 저장 (pid 격리)


def test_local_files_roundtrip_and_isolation(tmp_path: Path):
    fs = LocalFileStore(tmp_path)
    key = fs.put("prj_a", "sources/규정.pdf", b"%PDF-a")
    fs.put("prj_b", "sources/규정.pdf", b"%PDF-b")
    assert key == "projects/prj_a/sources/규정.pdf"
    assert fs.get("prj_a", "sources/규정.pdf") == b"%PDF-a"
    assert fs.get("prj_b", "sources/규정.pdf") == b"%PDF-b"
    assert fs.list("prj_a") == ["sources/규정.pdf"]
    assert not list((tmp_path / "projects" / "prj_a" / "sources").glob(".tmp-*"))
    fs.delete("prj_a", "sources/규정.pdf")
    assert not fs.exists("prj_a", "sources/규정.pdf") and fs.exists("prj_b", "sources/규정.pdf")


@pytest.mark.parametrize(
    "rel",
    [
        "../prj_b/sources/x.pdf",
        "sources/../../prj_b/x",
        "/etc/passwd",
        "C:/Windows/x",
        "a\\..\\..\\b",
        "",
        "a//b",
        "a/./b",
        "x\x00y",
    ],
)
def test_path_escape_rejected(tmp_path: Path, rel: str):
    fs = LocalFileStore(tmp_path)
    with pytest.raises(PathEscapeError):
        fs.put("prj_a", rel, b"x")


@pytest.mark.parametrize("pid", ["../x", "a/b", "", "x" * 41, "프로젝트"])
def test_bad_project_id_rejected(pid: str):
    with pytest.raises(PathEscapeError):
        project_key(pid, "a.txt")


def test_blob_store_not_faked(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    with pytest.raises(NotConfiguredError):
        BlobFileStore()


def test_assessment_migration_preserves_referenced_rows(migrated_url: str):
    from rag_studio.storage.migrate import downgrade, upgrade
    from rag_studio.storage.models_data import Dataset, EvalCaseRow

    db = Database(migrated_url)
    with db.session() as s:
        s.add(Project(id="migration_project", name="평가셋 이전 검증"))
        s.flush()
        s.add(Dataset(id="migration_dataset", project_id="migration_project", name="DEV", version=1))
        s.flush()
        s.add(
            EvalCaseRow(
                id="migration_case",
                project_id="migration_project",
                dataset_id="migration_dataset",
                seq=1,
                question="원문 질문",
                origin="human",
            )
        )
    downgrade(migrated_url, "0017")
    with db.engine.connect() as c:
        assert c.exec_driver_sql("SELECT question FROM eval_cases WHERE id='migration_case'").scalar() == "원문 질문"
        if db.engine.dialect.name == "sqlite":
            assert not c.exec_driver_sql("PRAGMA foreign_key_check").all()
    upgrade(migrated_url)
    with db.session() as s:
        case = s.get(EvalCaseRow, "migration_case")
        assert case is not None and case.question == "원문 질문"
        assert s.get(Dataset, "migration_dataset") is not None
    db.engine.dispose()
