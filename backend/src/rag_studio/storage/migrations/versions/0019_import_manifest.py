"""공식 평가 문항의 원본 변환 매니페스트."""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("datasets", sa.Column("import_manifest", sa.JSON(), nullable=True))


def downgrade() -> None:
    # 참조 중인 datasets 테이블을 재생성하지 않는다.
    op.drop_column("datasets", "import_manifest")
