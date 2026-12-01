# ADR 0002 · 저장 어댑터: SQLite+폴더(로컬) / Postgres+Blob(Vercel)

- 상태: 채택 (2026-12-01, STEP 00) · v3.1 배포 결정 반영
- 근거: PLAN.md PART 11 'Vercel 배포', PART 12 '저장 어댑터'

## 맥락
로컬 모드는 설치 없는 단일 파일 DB가 맞다. Vercel 함수 파일시스템은 읽기 전용이고 /tmp(최대 500MB)는 인스턴스와 함께 사라져 영구 저장이 안 된다.

## 결정
- 메타데이터: SQLAlchemy 2.x 모델·Alembic 마이그레이션 하나로 SQLite(WAL)와 Postgres(Neon, Marketplace)를 지원한다. DB 전용 기능(pgvector 등)은 어댑터 안에만 둔다.
- 파일: `FileStore` 인터페이스 — 로컬 폴더(`projects/<pid>/…`) / Vercel Blob(키 접두사 `projects/<pid>/`).
- 벡터: 로컬 NumPy 정확 검색 → LanceDB(규모) / Vercel pgvector.
- CI는 같은 DB 테스트 묶음을 SQLite와 Postgres(+pgvector 서비스 컨테이너)에서 두 번 실행한다(STEP 01).

## 대안
- Vercel에서도 SQLite: 영구 저장 불가 → 제외.
- DuckDB: 트랜잭션 쓰기 패턴 부적합 → 제외.

## 결과
- 쿼리는 리포지터리 계층에서만 작성하고 모든 쿼리에 project_id 조건을 강제한다(절대 규칙 5).
- 검증: core_backend 스파이크에서 SQLAlchemy + SQLite WAL + 한글 데이터, psycopg 드라이버 설치를 Windows에서 확인. Postgres 실제 연결은 STEP 01 CI에서 확인한다.
