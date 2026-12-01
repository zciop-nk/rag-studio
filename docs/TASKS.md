# RAG Studio — 작업 목록 (STEP 00~16)

규칙: STEP 단위 브랜치, 시작 전 계획 보고, 완료 보고 형식은 CLAUDE.md. 앞 STEP 완료 조건이 통과되기 전 다음 STEP 시작 금지.

규모: S(1–2 세션) · M(3–5) · L(6–10) · XL(10+) — 추정치, 실측으로 보정.

## STEP 00 기술 검증·계약

- **구현**: Windows 11 설치 스파이크(pypdf·Kiwi·sentence-transformers CPU·LanceDB·Docling) · Vercel Python 함수 배포 테스트(FastAPI 번들 크기·콜드스타트·300초 제한·Postgres/Blob/Queues 연결) · Vercel 임베딩 후보 비교(① 500MB 안의 경량 ONNX 다국어 모델 ② 임베딩 API — 번들 크기·한국어 품질·지연·비용) · 라이선스 원문 대조 · schemas.py·fixture·계약 테스트 · ADR 11개(Vercel 임베딩 결정 포함)
- **기술**: docs/spikes, domain/schemas.py
- **선행·규모**: 없음 · 규모 M
- **관련 화면**: —
- **완료 조건**: 스파이크 결과표(설치 시간·RAM·실패, Vercel 번들 MB·콜드스타트) · Vercel 임베딩 ADR · Vercel 한도 공식 문서 재확인 기록 · 계약 테스트 통과
- **실패 시**: 실패 라이브러리는 대체안으로 ADR 수정
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 01 저장소·환경

- **구현**: 스캐폴드 · uv/pnpm lock · FastAPI·React 셸 · SQLAlchemy+Alembic(SQLite·Postgres 둘 다) · 저장 어댑터 골격 · CI(Windows+Linux, Postgres+pgvector 서비스 컨테이너로 같은 DB 테스트 2회) · 토큰 lint · 비밀 검사 · CLAUDE.md·design/ 반영 · deploy/vercel 골격
- **기술**: Vite, Alembic, GH Actions, deploy/vercel
- **선행·규모**: 00 · S
- **관련 화면**: —
- **완료 조건**: 빈 Windows PC에서 명령 1회로 실행 · CI 녹색(SQLite·Postgres 둘 다) · 토큰 위반 시 CI 실패
- **실패 시**: 단순 구성으로 축소 후 재시도
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 02 디자인 시스템·프로젝트

- **구현**: 토큰·기본 컴포넌트 12종 · 앱 셸(1280~1920) · Pretendard 내장 · G01·G01-E·G02·P01(골격)·P20 · 프로젝트 CRUD·격리 · ST01·ST06·ST09
- **기술**: shadcn/ui, Tailwind, TanStack Query
- **선행·규모**: 01 · M
- **관련 화면**: G01, G01-E, G02, P01, P20, ST01, ST06, ST09
- **완료 조건**: 격리 테스트 · axe 0 치명 · 세 폭 스크린샷 · keep-all 줄바꿈
- **실패 시**: 컴포넌트 최소 세트 먼저
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 03 자료·데이터·Job

- **구현**: 업로드·해시·리비전 · PDF·DOCX·TXT·MD·CSV·JSON 파서 · Docling OCR 어댑터 · 청킹 · 품질 이슈 · 중복 · 스냅샷 · P02·P03 Split View · Job 러너·P18·P18-E
- **기술**: pypdf, Docling, pdfjs-dist
- **선행·규모**: 02 · L
- **관련 화면**: P02, P03, P18, P18-E
- **완료 조건**: 손상·위장·2단·스캔 PDF · locator 역추적 100% · 스냅샷 해시 재현 · 강제 종료 interrupted
- **실패 시**: OCR 품질 미달 시 경고 표시로 출시, 개선은 15
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 04 Builder·검색

- **구현**: PipelineSpec·노드 레지스트리·JSON Schema 폼 · BM25(Kiwi)·Dense·Hybrid·필터·재순위·sparse·parent-child·multi-query · 색인 · P04(가이드)·P05
- **기술**: @xyflow/react, sentence-transformers
- **선행·규모**: 03 · XL
- **관련 화면**: P04, P05
- **완료 조건**: BM25·RRF 수기값 일치 · UI 변경→dry-run 반영 스냅샷 테스트 · 모델 불일치 차단
- **실패 시**: 캔버스 지연 시 같은 spec을 폼으로 먼저
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 05 Playground·생성

- **구현**: 질의 API · 추출형 + Ollama·외부 LLM 어댑터 · 인용 검증 · Trace · P07·P08·P09 · ST02 · 비용 확인
- **기술**: httpx, Ollama
- **선행·규모**: 04 · L
- **관련 화면**: P07, P08, P09, ST02
- **완료 조건**: 위조 인용 차단 · 문서 내 지시문 무시 · 0원 한도 호출 0회
- **실패 시**: LLM 어댑터는 Ollama 하나부터
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 06 평가셋·평가

- **구현**: Dataset·split·잠금 · P10·P11 · 결정적 지표 · LLM 판정(추정 표시) · 자동 질문 생성(검수 필수) · P12·P13·P14 · 실패 판정 7종
- **기술**: engines/benchmark, evaluation
- **선행·규모**: 05 · XL
- **관련 화면**: P10, P11, P12, P13, P14
- **완료 조건**: 지표 수기 fixture 일치 · 실패 0 vs N/A · split 누수 0
- **실패 시**: LLM 판정은 결정 지표 뒤로
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 07 실험·통계

- **구현**: 조건 고정 · 후보 실행 · 쌍 부트스트랩 구간·순열 검정 · P15·P06 · 활성화 승인 · P01 변화 문장 완성
- **기술**: NumPy, Recharts
- **선행·규모**: 06 · M
- **관련 화면**: P06, P15
- **완료 조건**: 재실행 재현성 · 구간 포함률 fixture · 조건 불일치 차단
- **실패 시**: 검정은 부트스트랩 하나부터
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 08 내보내기

- **구현**: rag_runtime 분리 · Python·FastAPI·Docker 패키지 · manifest·라이선스·비밀 검사 · clean venv 검증 · GitHub 저장소 생성(승인 후) · P19
- **기술**: uv, export/
- **선행·규모**: 07 · L
- **관련 화면**: P19
- **완료 조건**: 새 폴더·새 venv /query · Studio와 순위 일치 · 원문·키 0 · Windows 실행
- **실패 시**: 검증 실패 원인 문서화 후 재시도
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 09 최적화·외부 RAG

- **구현**: 격자+가지치기·Bayesian 탐색 · 예산 차단 · P16 · HTTP 어댑터·JSONL·매핑·capability · SSRF 방어 · 공식 scorer 어댑터 · P17
- **기술**: Optuna, httpx
- **선행·규모**: 07 · L
- **관련 화면**: P16, P17
- **완료 조건**: 예산 도달 중단 · SSRF 케이스 · answer-only N/A
- **실패 시**: Bayesian은 격자 검증 후
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 10 맥락·추론

- **구현**: 이력 선택·재작성·주제 전환 · 시간 필터·기준일 · 질문 분해 · 충돌 · multi-hop · 적응형 검색 · 대화 그룹 평가
- **기술**: engines/context·reasoning
- **선행·규모**: 06 · XL
- **관련 화면**: —
- **완료 조건**: 상대 시간 테스트 30개 · 턴별 지표 · 기능별 단독 실험 이득 확인
- **실패 시**: 이득 미확인 기능은 ‘실험적’ 표시
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 11 학습 지원

- **구현**: 추천 구성 마법사 P04-W(규칙 버전 관리) · 개념 도움말 G05 · glossary.yaml 커버리지 검사 · 지표 해설
- **기술**: docs/glossary.yaml
- **선행·규모**: 07 · M
- **관련 화면**: G05, P04-W
- **완료 조건**: 같은 통계 = 같은 추천 · 용어 커버리지 100% · 도움말 수치 = 리포트 값
- **실패 시**: 용어 먼저, 마법사 뒤
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 12 모델·운영

- **구현**: ST03·ST04·ST05·ST08·ST10 · 모델 다운로드·해시·사용처 · 백업·복원 · 회귀 검사 · 환경 진단 · .rsproj 내보내기/가져오기
- **기술**: huggingface_hub
- **선행·규모**: 04 · M
- **관련 화면**: ST03, ST04, ST05, ST08, ST10
- **완료 조건**: 모델 삭제 영향 표시 · 백업 왕복 해시 · .rsproj 왕복
- **실패 시**: 백업은 폴더 복사 방식부터
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 13 자유 구성·재사용

- **구현**: 자유 DAG 편집(포트 타입·순환 검증) · G03 템플릿 · G04 명령 팔레트 · ST07
- **기술**: @xyflow/react
- **선행·규모**: 04·07 · L
- **관련 화면**: G03, G04, P04, ST07
- **완료 조건**: 가이드↔자유 왕복 spec 보존 · 순환 차단
- **실패 시**: 자유 모드는 기능 플래그로
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 14 Vercel 배포

- **구현**: Vercel 프로젝트·deploy/vercel(vercel.json·함수 진입점·크론) · Deployment Protection(Vercel Authentication, 범위 All Deployments) + 앱 소유자 세션 · A01·ST11(배포·접근) · Postgres(Neon·pgvector)·Vercel Blob 어댑터 실연결 · Job 백엔드 Queues/Workflows(300초 안 조각·체크포인트·재개, 러너 인터페이스 유지) · .rsproj Blob 직접 업로드·모델 일치 검사 · Hobby 사용량 경고(Active CPU·Blob·DB) · 하루 1회 백업 크론(DB 덤프 → Blob) · PART 11 Vercel 보안 기준 전부 · 휴대폰 읽기 전용
- **기술**: vercel CLI, Neon(Marketplace), Vercel Blob, Vercel Queues/Workflows
- **선행·규모**: 12 · L
- **관련 화면**: A01, ST11
- **완료 조건**: Vercel 인증 없이 접근 불가(curl로 확인) · 300초 넘는 작업이 쪼개져 완주(중간 중단 후 재개 포함) · 로컬 색인 .rsproj 업로드 후 질의 성공 · Hobby 한도 경고 동작(70%·90% fixture) · PART 11 Vercel 보안 표 전 항목 통과 · 무거운 모델이 번들에 없음
- **실패 시**: Queues가 막히면 Workflows, 둘 다 막히면 열린 탭이 다음 조각을 호출하는 방식으로 축소
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 15 통합 검수

- **구현**: 18개 상태 전수 · Windows 100/125/150% 렌더링 · 다크 모드 · 접근성 수동 · 버튼 전수표 · 사용성 테스트 3–5명
- **기술**: Playwright, axe
- **선행·규모**: 05~14 · M
- **관련 화면**: —
- **완료 조건**: 전수표 100% · Windows 실기 확인 · 과업 완주율 기록
- **실패 시**: 심각도 기준으로 보류 결정
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험

## STEP 16 릴리스

- **구현**: 설치 가이드 · 데이터/모델 카드 · 2개 도메인 dogfooding · 실측 보고 · Vercel 배포 운영 1주 · 한계 문서
- **기술**: docs/, GH Release
- **선행·규모**: 15 · S
- **관련 화면**: —
- **완료 조건**: 깨끗한 Windows 설치→완주 · Vercel 1주 무장애(Hobby 한도 안) · 실패·미검증 공개
- **실패 시**: 필수 실패 시 보류
- **완료 보고**: 변경 요약 / 바뀐 파일 / 실행 명령과 결과 / 완료 조건별 통과·실패 / 미검증 / 다음 STEP 위험
