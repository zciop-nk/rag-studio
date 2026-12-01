# Vercel 배포 골격 (STEP 01)

STEP 14에서 완성한다. 지금은 구조와 규칙만 둔다. **아직 배포하지 않았고, 소유자 Vercel 계정 연결이 필요하다**(docs/progress.md).

## 구조 (예정)

| 파일 | 역할 |
|---|---|
| `vercel.json` | 빌드 명령(프론트 정적 빌드), Python 함수 경로, 하루 1회 백업 크론 |
| `api/index.py` | `rag_studio.app:create_app()`을 `RAG_STUDIO_MODE=vercel`로 내보내는 ASGI 진입점 |

## 규칙 (PLAN PART 11, CLAUDE.md 절대 규칙 9)

- 함수 번들에 PyTorch·sentence-transformers·Docling·재순위 모델을 넣지 않는다. 임베딩은 ADR 0009의 양자화 ONNX.
- `DATABASE_URL`은 Neon Postgres(Marketplace), 파일은 Vercel Blob(`BLOB_READ_WRITE_TOKEN`).
- Deployment Protection → Vercel Authentication, 범위 **All Deployments**.
- 환경 변수: `RAG_STUDIO_MODE=vercel`, `DATABASE_URL`, `BLOB_READ_WRITE_TOKEN`, `OWNER_PASSWORD_HASH`, `CRON_SECRET` (모두 Sensitive).
- 긴 작업은 300초 안 조각 + 체크포인트(ADR 0003).
