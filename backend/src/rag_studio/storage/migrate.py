"""Alembic 마이그레이션 실행(코드에서 호출). 마이그레이션 파일은 storage/migrations/."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def alembic_config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def upgrade(url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def downgrade(url: str, revision: str = "base") -> None:
    cfg = alembic_config(url)
    cfg.attributes["drop_all_tables"] = revision == "base"
    command.downgrade(cfg, revision)
