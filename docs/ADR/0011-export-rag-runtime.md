# ADR 0011 · 내보내기는 rag_runtime 고정

- 상태: 채택 (2026-12-01, STEP 00)
- 근거: PLAN.md PART 13, STEP 08

## 결정
- `backend/src/rag_studio/runtime`(rag_runtime)은 내보내기 패키지에 그대로 들어가는 실행 엔진이다. FastAPI 라우터·DB 등 Studio 전용 의존을 import하지 못하게 lint 규칙으로 막는다(STEP 01에서 추가).
- 내보내기 패키지는 같은 PipelineSpec과 같은 버전의 rag_runtime을 담고, 새 폴더·새 venv에서 Studio와 같은 순위를 내는지 실행으로 검증한다.
- AGPL 어댑터는 포함할 수 없다(라이선스 메타로 manifest 생성).

## 결과
- 계약: PipelineSpec·Run 스키마가 runtime과 Studio의 공통 언어다.
