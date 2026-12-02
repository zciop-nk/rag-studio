"""PostgreSQL 원격 벡터 저장. SQLite는 기존 NumPy 사용."""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        op.execute(
            "CREATE TABLE rag_vectors ("
            "project_id VARCHAR(40) NOT NULL REFERENCES projects(id), "
            "index_id VARCHAR(40) NOT NULL REFERENCES indexes(id), "
            "node_id VARCHAR(80) NOT NULL, chunk_id VARCHAR(40) NOT NULL REFERENCES chunks(id), "
            "ordinal INTEGER NOT NULL, embedding vector NOT NULL, "
            "PRIMARY KEY (project_id, index_id, node_id, chunk_id))"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TABLE rag_vectors")
