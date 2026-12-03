"""공식 평가셋, 원본 문항 식별자 및 AI 생성 기록."""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("datasets", sa.Column("split_policy", sa.String(16), nullable=False, server_default="internal"))
    op.add_column("datasets", sa.Column("generation_history", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("eval_cases", sa.Column("external_id", sa.String(200), nullable=True))
    op.add_column("eval_cases", sa.Column("source_split", sa.String(8), nullable=True))
    op.add_column("eval_cases", sa.Column("answer_only", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("eval_cases") as batch:
        batch.drop_column("answer_only")
        batch.drop_column("source_split")
        batch.drop_column("external_id")
    with op.batch_alter_table("datasets") as batch:
        batch.drop_column("generation_history")
        batch.drop_column("split_policy")
