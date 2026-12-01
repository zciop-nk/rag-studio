"""프로젝트 확장(모드·예산·설정·샘플·보관·휴지통), Idempotency-Key, 사용량 기록

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as b:
        b.add_column(sa.Column("modes", sa.JSON, nullable=False, server_default="[]"))
        b.add_column(sa.Column("budget_limit", sa.Float, nullable=False, server_default="0"))
        b.add_column(sa.Column("settings", sa.JSON, nullable=False, server_default="{}"))
        b.add_column(sa.Column("is_sample", sa.Boolean, nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("route", sa.String(100), primary_key=True),
        sa.Column("status_code", sa.Integer, nullable=False),
        sa.Column("response", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "usage_records",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("tokens_in", sa.Integer, nullable=False),
        sa.Column("tokens_out", sa.Integer, nullable=False),
        sa.Column("cost_est", sa.Float, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("usage_records")
    op.drop_table("idempotency_keys")
    with op.batch_alter_table("projects") as b:
        for col in ("deleted_at", "archived_at", "is_sample", "settings", "budget_limit", "modes"):
            b.drop_column(col)
