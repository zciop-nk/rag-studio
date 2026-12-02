"""최종 평가 예약 및 직렬화

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    gate = op.create_table(
        "evaluation_gate",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("epoch", sa.Integer, nullable=False),
    )
    op.bulk_insert(gate, [{"id": 1, "epoch": 0}])
    op.create_table(
        "final_test_uses",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("evaluation_id", sa.String(40), sa.ForeignKey("evaluations.id"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("final_test_uses")
    op.drop_table("evaluation_gate")
