"""평가별 유료 비용 예약 범위

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("budget_reservations", sa.Column("evaluation_id", sa.String(40), nullable=True))
    op.create_index("ix_budget_reservations_evaluation_id", "budget_reservations", ["evaluation_id"])


def downgrade() -> None:
    op.drop_index("ix_budget_reservations_evaluation_id", table_name="budget_reservations")
    with op.batch_alter_table("budget_reservations") as batch:
        batch.drop_column("evaluation_id")
