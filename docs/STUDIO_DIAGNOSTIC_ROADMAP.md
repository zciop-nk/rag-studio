# RAG Studio: 진단·개선 작업 환경
2026-12-08. 기존 검색 엔진 보존, 제품 기본값 변경 금지. 팀 태양광 자료/코드 복사 금지.
## 비교 근거
- LangSmith: https://docs.langchain.com/langsmith/evaluation-types ; trace/evaluation, online judge와 Deep Agents 문제 탐지·수정 제안 지원. 차별화 독점 주장 금지.
- AutoRAG 기존 AutoML: https://autorag-docs.nomadamas.org/optimization/optimization.html ; 후보 탐색과 평가. 현재 저장소는 로컬 검색 agent 방향도 제공: https://github.com/Marker-Inc-Korea/AutoRAG .
- Ragas: https://docs.ragas.io/en/latest/references/ ; metric/testset. 선택적 adapter 후보.
- LangGraph: https://docs.langchain.com/oss/python/langgraph/overview ; 상태 관리 및 지속 실행 후보. 전체 엔진 대체 아님.
## 단계 및 합격 기준
1. P0 로컬 UX·DB·평가 정의: #67, 이전 SQLite 복구는 미완료. 지표 버전 유지, 근거 커버리지 별도, test 노출 금지.
2. P0 원인→개선 가설: 이 PR은 수동 점검 필요/관측 신호 없음/비교 후보 상태를 분리하고, 기존 승인형 실험에 연결한다. 검색 문제 우선, 답변 문제는 검색·모델 고정. 비용·실행·적용 자동 승인 금지.
3. P1 반복 실행: 상태 계약(evaluation_id, dataset fingerprint, snapshot, baseline, candidate hash, budget, attempt, stop reason), LangGraph optional PoC 및 기존 job queue와 중복/재시작/취소/멱등성 비교. 실제 모델 호출은 명시 승인. 새 구성 자동 활성화 없음. 동일 DEV에서 no regression와 개선량 확인, 독립 검증 분리.
4. P1 구조 청킹·시간 적용성·질문 분해·코드 정밀 검색·근거 기반 생성: 하나씩 공개 데이터 A/B, 질문별 회귀 및 지연/토큰 기록. 동일 원문/모델/버전 비교. 기본 활성화는 별도 승인.
5. P2 LangChain/Ragas optional adapter, 사용자 정의 scorer 계약, 실행 Manifest, 내보내기 재현. 모델/라이브러리 버전 고정, 외부 전송 기본 차단. 
## 제품 성공 지표
- 동일 질문에서 원인을 실제 추적으로 설명하고 수정 가설을 제안한 비율.
- 동일 자료·DEV에서 검색/생성 점수 상승과 기존 성공 문항 무하락 비율.
- 별도 최종 평가, 사람 승인, 실패 복구, 실제 재현 가능한 export.
- 실데이터 성능 비교 전에는 경쟁 우위로 주장하지 않음.
