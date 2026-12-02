"""평가 실행·문항 결과

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "evaluations",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("dataset_id", sa.String(40), sa.ForeignKey("datasets.id"), nullable=False, index=True),
        sa.Column("split", sa.String(8), nullable=True),
        sa.Column("target", sa.String(80), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("snapshot_id", sa.String(40), nullable=False),
        sa.Column("index_id", sa.String(40), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("k", sa.Integer, nullable=False),
        sa.Column("metrics", sa.JSON, nullable=False),
        sa.Column("metric_def_version", sa.String(16), nullable=False),
        sa.Column("limits", sa.JSON, nullable=False),
        sa.Column("preflight", sa.JSON, nullable=False),
        sa.Column("case_ids", sa.JSON, nullable=False),
        sa.Column("job_id", sa.String(40), nullable=True),
        sa.Column("results", sa.JSON, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("ended_at", TS, nullable=True),
    )
    op.create_table(
        "case_results",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("evaluation_id", sa.String(40), sa.ForeignKey("evaluations.id"), nullable=False, index=True),
        sa.Column("case_id", sa.String(40), nullable=False),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("run_id", sa.String(40), nullable=True),
        sa.Column("failed", sa.Boolean, nullable=False),
        sa.Column("failure_reason", sa.String(200), nullable=True),
        sa.Column("candidates", sa.JSON, nullable=False),
        sa.Column("answer_status", sa.String(16), nullable=True),
        sa.Column("values", sa.JSON, nullable=False),
        sa.Column("cause", sa.String(24), nullable=True),
        sa.Column("diagnosis", sa.JSON, nullable=False),
        sa.Column("confirmed_cause", sa.String(24), nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("latency_ms", sa.Float, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("evaluation_id", "case_id", name="uq_case_result"),
    )


def downgrade() -> None:
    op.drop_table("case_results")
    op.drop_table("evaluations")
