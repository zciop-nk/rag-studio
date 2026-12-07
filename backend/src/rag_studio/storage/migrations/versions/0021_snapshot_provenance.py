"""기존 스냅샷은 미검증 상태로 보존하고 새 스냅샷의 근거 지문을 저장한다."""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("snapshots", sa.Column("provenance_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("snapshots", "provenance_hash")
