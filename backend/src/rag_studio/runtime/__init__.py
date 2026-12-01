"""rag_runtime: 내보내기 패키지에 그대로 들어가는 실행 엔진(ADR 0011).

Studio 전용 의존(fastapi, sqlalchemy, alembic, psycopg, rag_studio.api/storage/app)을 import하지 않는다.
tests/backend/unit/test_runtime_boundary.py가 이 규칙을 검사한다.
"""
