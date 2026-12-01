# ADR 0001 · React SPA + FastAPI 분리

- 상태: 채택 (2026-12-01, STEP 00)
- 근거: PLAN.md PART 10 '핵심 결정'

## 맥락
노드 캔버스·원문 Split View·대화형 Playground·다중 패널이 필요하다. 단일 Python UI(Streamlit 등)는 재실행 모델과 컴포넌트 한계 때문에 캔버스·PDF 강조를 만들기 어렵다.

## 결정
- 프론트: TypeScript + React + Vite. 백엔드: Python 3.12 + FastAPI + Pydantic v2.
- 계약 우선: Pydantic 모델 → OpenAPI → openapi-typescript로 프론트 타입 생성.
- 로컬 배포는 `rag-studio` 명령 하나로 FastAPI(127.0.0.1:8765)가 빌드된 정적 파일까지 제공한다. Vercel은 정적 프론트 + Python 함수.

## 대안
- Streamlit·NiceGUI·Reflex: 복잡한 인터랙션 불가 → 제외.
- Tauri/Electron: 패키징 부담. STEP 15 이후 재평가.

## 결과
- 두 언어를 쓰지만 계약 테스트(tests/backend/contract)로 어긋남을 막는다.
- 검증: STEP 00 core_backend 스파이크에서 FastAPI·Pydantic이 Windows Python 3.12에 설치·동작함(docs/spikes/README.md).
