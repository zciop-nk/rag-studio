# ADR 0003 · Job 러너 인터페이스 하나, 백엔드 교체(로컬 worker / Vercel Queues·Workflows)

- 상태: 채택 (2026-12-01, STEP 00)
- 근거: PLAN.md PART 11 '긴 작업 · 300초 단위 분할'

## 맥락
색인·평가·최적화는 수 분~수 시간 걸린다. 로컬은 프로세스 하나로 충분하지만 Vercel Hobby 함수는 최대 300초이고 상시 프로세스가 없다.

## 결정
- 러너 인터페이스(제출·진행·취소·재시도·이벤트)는 하나로 둔다.
- 백엔드: `LocalWorker`(DB 큐 + worker 1개 + SSE) / `VercelQueue`(Queues, 베타) 또는 `VercelWorkflow`(Workflows Python, 베타).
- 작업은 조각 단위(색인=문서 묶음, 평가=케이스 묶음, 최적화=후보 1개), 조각 목표 240초 이하.
- 조각마다 `JobCheckpoint(job_id, seq, cursor, done_keys, partial_ref)`를 커밋하고, 재실행은 `job_id:seq` 키로 멱등.
- 로컬 worker도 같은 체크포인트 규칙을 따른다(두 모드 결과 동일).

## 대안
- Celery+Redis: Windows 지원 약함, Vercel 상시 프로세스 불가 → 제외.
- 브라우저 탭이 다음 조각을 호출: Queues·Workflows가 모두 막혔을 때의 축소 경로로만 둔다.

## 결과
- 계약: `domain/schemas.py`의 `JobStatus`, `JobCheckpoint`(계약 테스트 포함).
- 미검증: Queues·Workflows Python SDK 실제 동작은 Vercel 계정 연결이 필요해 소유자 확인 항목으로 남긴다.
