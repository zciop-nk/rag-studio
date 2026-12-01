"""청크·품질 이슈·스냅샷, 리비전 text_hash·minhash

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("document_revisions") as b:
        b.add_column(sa.Column("text_hash", sa.String(64), nullable=True))
        b.add_column(sa.Column("minhash", sa.JSON, nullable=True))
    op.create_table(
        "chunks",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("document_id", sa.String(40), nullable=False, index=True),
        sa.Column("revision_id", sa.String(40), sa.ForeignKey("document_revisions.id"), nullable=False, index=True),
        sa.Column("config_hash", sa.String(64), nullable=False, index=True),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("page", sa.Integer, nullable=True),
        sa.Column("char_start", sa.Integer, nullable=False),
        sa.Column("char_end", sa.Integer, nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.UniqueConstraint("revision_id", "config_hash", "seq", name="uq_chunk_rev_cfg_seq"),
    )
    op.create_table(
        "quality_issues",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("document_id", sa.String(40), nullable=False, index=True),
        sa.Column("revision_id", sa.String(40), nullable=False, index=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("data", sa.JSON, nullable=True),
        sa.Column("resolution", sa.String(40), nullable=True),
        sa.Column("resolved_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), nullable=False, index=True),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("revision_ids", sa.JSON, nullable=False),
        sa.Column("chunk_config", sa.JSON, nullable=False),
        sa.Column("chunk_config_hash", sa.String(64), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("chunk_count", sa.Integer, nullable=False),
        sa.Column("excluded", sa.JSON, nullable=False),
        sa.Column("job_id", sa.String(40), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("project_id", "seq", name="uq_snapshot_project_seq"),
    )


def downgrade() -> None:
    op.drop_table("snapshots")
    op.drop_table("quality_issues")
    op.drop_table("chunks")
    with op.batch_alter_table("document_revisions") as b:
        b.drop_column("minhash")
        b.drop_column("text_hash")
