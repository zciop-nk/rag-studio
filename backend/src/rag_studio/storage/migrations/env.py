from __future__ import annotations

from alembic import context

from rag_studio.storage.db import Base, make_engine

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    url = config.get_main_option("sqlalchemy.url") or ""
    engine = make_engine(url)
    with engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            # Alembic batch 교체 중 참조 테이블을 잃지 않도록 전용 연결만 FK 검사를 유예한다.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
            try:
                with connection.begin():
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
                    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
                    context.run_migrations()
                    if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
                        raise RuntimeError("마이그레이션 외래 키 검사에 실패했습니다")
            finally:
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()
        else:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    engine.dispose()


run_migrations_online()
