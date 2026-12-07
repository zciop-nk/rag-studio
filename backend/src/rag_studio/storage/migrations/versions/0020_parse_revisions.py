"""동일 원문 SHA-256의 독립 파싱 리비전 허용."""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("document_revisions") as batch:
        batch.drop_constraint("uq_revision_project_sha", type_="unique")
        batch.create_index("ix_revision_project_sha", ["project_id", "sha256"])


def downgrade() -> None:
    # base 삭제는 명시적으로 모든 테이블을 제거하는 경우에만 복원 제약을 생략한다.
    cfg = op.get_context().config
    if cfg is not None and cfg.attributes.get("drop_all_tables"):
        return
    bind = op.get_bind()
    duplicates = bind.execute(
        sa.text(
            "SELECT project_id, sha256 FROM document_revisions "
            "GROUP BY project_id, sha256 HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicates:
        raise RuntimeError("재파싱 리비전이 있어 무손실 다운그레이드할 수 없습니다. 백업을 사용하세요.")
    with op.batch_alter_table("document_revisions") as batch:
        batch.drop_index("ix_revision_project_sha")
        batch.create_unique_constraint("uq_revision_project_sha", ["project_id", "sha256"])
