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
    # SQLite 3.35+ 및 PostgreSQL의 native DROP COLUMN: 참조 테이블 재생성 금지.
    op.drop_column("eval_cases", "answer_only")
    op.drop_column("eval_cases", "source_split")
    op.drop_column("eval_cases", "external_id")
    op.drop_column("datasets", "generation_history")
    op.drop_column("datasets", "split_policy")
