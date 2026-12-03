# STEP 15 — 통합 검수 기준 및 기록

기준: PLAN PART 07/15, TASKS STEP15. STEP14 PR #36 main 663cfc2의 CI 7/7. 소유자 요청에 따라 Vercel 실제 배포는 별도 보류한다.

## 검수 범위
- 기존 E2E 35개의 실제 데이터/버전/평가/실험/내보내기/복구/자유 DAG 흐름을 회귀 검사.
- STEP15 신규: 테마 DB 저장 및 재접속·OS 설정 변화, skip link, 명령 모달 focus 복귀, radio 방향키 및 모드 전환 명세 보존. 라이트·다크 각 25 화면 진입 및 실제 DOM 제어 요소 목록/비활성/href, axe 결과(중대·치명 차단), 가로 넘침, 스크린샷. Windows Chromium runner와 Linux Chromium에서 1920×1080/1,1536×864/1.25,1280×720/1.5 에뮬레이션. 실제 OS 배율·Edge·물리 기기와 동일한 검증으로 간주하지 않는다.
- axe는 자동 검출 범위뿐. 모든 심각도 JSON을 남기고 P0(데이터 손실/보안/실행 불가), P1(핵심 과업 막힘/중대 접근성), P2(정렬/일관성) 분류. 아래는 수정 전 실제 CI 증거이며 신규 게이트 결과와 구분한다.
- 모든 버튼 클릭을 자동 생성하는 대신 안전한 명시적 과업을 실행한다. 삭제/유료/외부 전송은 무차별 클릭 금지. DOM 인벤토리는 버튼 목록이며 작동률 분모나 100% 완료의 증거가 아니다.

## 18 상태 추적표 (증거 위치 / 현재 범위)
| 상태 | 기존 또는 신규 실행 증거 | 잔여 수동 확인 |
|---|---|---|
| 첫 실행·빈 상태 | step02 G01-E | 첫 사용자 이해 |
| 입력 중 | step02 G02 잘못된 이름 / App.test | 중복 이름 안내 |
| 설정 미완료 | step04 Builder / step15 빈 구성 | 실제 ONNX 미설치 진입 |
| 저장 완료 | step04 버전 저장, step13 초안 저장 | 저장/활성 혼동 |
| 업로드·처리 중 | step03 업로드 | 대형 파일 OCR 진행 |
| 인덱싱 중 | step04 실제 색인 | 진행 중 이전 색인 |
| 실행 중 | step06b 평가 | 진행 중 취소 |
| 부분 성공 | step03 P18 상세, step06b 실패 분모 | 부분 결과 해석 |
| 실행 실패 | step03 P18-E | 복구 안내 |
| 시간 초과 | step06b P14 TIMEOUT | P07 실제 질문 타임아웃 |
| 취소·재시작 | test_evaluations.py 원격 취소/롤백, step03 재실행 | 실제 로컬 중단 후 재시작 |
| 모델 미설치 | step12 라이브러리, 백엔드 모델 검사 | 실제 모델 다운로드 |
| API 연결 실패 | step05 Ollama 실패 / step09 외부 전송 차단 | 실제 외부 승인된 API |
| 비용 한도 초과 | step06b preflight, test_budget_reservations.py | 유료 호출 없이 확인 |
| 평가 데이터 부족 | step06b preflight, step09 N/A | 검수 이동 |
| 삭제·복구 | step02 P20 되돌리기 | 30일 경계 |
| 버전 충돌 | 백엔드 test_pipelines.py etag | 두 브라우저 실제 충돌 UX |
| 내보내기 실패 | step08 검증 성공 + 백엔드 실패 회귀 | 실패 로그 UI 실제 시나리오 |

## 버튼 검수
CI e2e-results의 test attachments JSON 및 스크린샷을 검수표 근거로 사용. 실제 실행은 기존 35개 및 신규 테스트 각각의 단언과 연결한다. 동적 모달·데이터 있는 상세 화면은 기존 E2E 시나리오와 수동 표를 추가 검수한다. 100% 작동률 미측정.

## 실기·사용성 (소유자 확인)
Windows 실제 디스플레이 100/125/150% 및 Edge/Chrome, Pretendard 차단/대체 글꼴, Ctrl+K, 탭 순서, NVDA 읽기, 원문 강조. 3~5명 과업: 설치/샘플→자료→색인→질문→평가→내보내기. 각 단계 도움 없이 성공/도움 후 성공/실패, 실제 초, 문제/관찰, 동의 여부. 완주율=도움 없는 전체 과업 완주 인원/참가 인원. 현재 참가자 0명, 완주율 — 미측정. 가상의 평가값 입력 금지.

| 참가 코드 | 시작/종료 | 도움 없이 완료 | 도움 후 완료 | 실패 단계 | 관찰 |
|---|---|---|---|---|---|
| — | — | — | — | — | 미측정 |

## 다음 STEP 위험
Vercel 실배포·원격 색인/최적화·LLM·실제 모델·외부 전송은 별도. 깨끗한 Windows 실제 PC 및 독립 참가자 사용성 검증 전 정식 릴리스로 표현하지 않는다.

## CI #150 실제 검수 (2026-12-03, c7d140a)
- [CI 7/7](https://github.com/zciop-nk/rag-studio/actions/runs/47058169269), Linux E2E 38/38, Windows STEP15 3/3, 프론트 15/15, Windows SQLite 404 passed / 7 skipped, 로컬 smoke PASS.
- [Windows 감사](https://github.com/zciop-nk/rag-studio/actions/runs/47058169269/artifacts/15695579213), [Linux 감사](https://github.com/zciop-nk/rag-studio/actions/runs/47058169269/artifacts/15695639284): 각각 68개 JSON(25화면×2 + 배율 18), critical 0, serious 2. 라이트 DB 및 보안 화면 성공 배지 #157F4F / #E5F3EC 대비 4.39:1 (4.5 미달). 그 외 기록된 위반 0.
- 수정: 라이트 성공 토큰 #126D44, 다크 유지; 초기 query pending 및 spinner 해제 후 감사; serious/critical 모두 실패 게이트. 신규 CI 재검증 필요. 자동 검사 범위 밖 화면과 실기·사용성은 미측정.
