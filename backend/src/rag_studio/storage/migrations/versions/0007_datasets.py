"""평가셋·평가 문항

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("frozen", sa.Boolean, nullable=False),
        sa.Column("parent_id", sa.String(40), nullable=True),
        sa.Column("split_seed", sa.Integer, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("frozen_at", TS, nullable=True),
        sa.UniqueConstraint("project_id", "name", "version", name="uq_dataset_name_version"),
    )
    op.create_table(
        "eval_cases",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("dataset_id", sa.String(40), sa.ForeignKey("datasets.id"), nullable=False, index=True),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answerable", sa.Boolean, nullable=False),
        sa.Column("gold_locators", sa.JSON, nullable=False),
        sa.Column("reference_answer", sa.Text, nullable=True),
        sa.Column("qtype", sa.String(40), nullable=True),
        sa.Column("group_id", sa.String(80), nullable=True),
        sa.Column("split", sa.String(8), nullable=True),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("review_status", sa.String(16), nullable=False),
        sa.Column("exclude_reason", sa.String(400), nullable=True),
        sa.Column("reviewed_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("eval_cases")
    op.drop_table("datasets")
