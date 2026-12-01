"""파이프라인·버전·색인

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "pipelines",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("draft_spec", sa.JSON, nullable=False),
        sa.Column("draft_etag", sa.Integer, nullable=False),
        sa.Column("active_version_id", sa.String(40), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "pipeline_versions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("pipeline_id", sa.String(40), sa.ForeignKey("pipelines.id"), nullable=False, index=True),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("spec", sa.JSON, nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("offline_hash", sa.String(64), nullable=False),
        sa.Column("note", sa.String(400), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("pipeline_id", "seq", name="uq_pipeline_version_seq"),
    )
    op.create_table(
        "indexes",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("snapshot_id", sa.String(40), nullable=False, index=True),
        sa.Column("offline_hash", sa.String(64), nullable=False, index=True),
        sa.Column("offline_spec", sa.JSON, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("models", sa.JSON, nullable=False),
        sa.Column("chunk_count", sa.Integer, nullable=False),
        sa.Column("job_id", sa.String(40), nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("indexes")
    op.drop_table("pipeline_versions")
    op.drop_table("pipelines")
