# 선택형 LangChain / LangGraph / Ragas 검증
2026-12-08. 기본 의존성/검색/생성 설정/유료 호출 변경 없음.
- LangChain RunnableLambda 및 Document로 실제 Studio 런타임 검색을 감싼다. 각 문항의 순위 및 원문 ID 동일성을 직접 엔진과 비교한다. 외부 LangChain 앱에서 사용할 수 있는 Python 어댑터이며 Studio 화면 연결은 아직 없다.
- 실제 LangGraph StateGraph의 evaluate → gate → 조건 분기를 공개 HotpotQA 16문항의 BM25/Adaptive/Decompose에서 실행한다. 모든 문항의 Recall/nDCG 회귀 금지, 동률은 개선 아님. 기존 제품 Job DB와 통합/체크포인터/사람 승인 이전 단계.
- 실제 Ragas ID 기반 Recall과 내부 직접 집합 점수를 비교, 추출형 답변 문자열 유사도와 정확 일치를 별도로 보고. 의미/충실성 판정 아님.
- 공식 버전/문서: https://docs.langchain.com/oss/python/langgraph/graph-api ; https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/context_recall/ ; https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/traditional/ .
- 각 선택 환경은 별도 CI overlay 설치, 데이터셋 원본 digest 및 버전 출력. 아직 설치 및 실행 검증 미완료. 기존 제품 환경과 무관. API key/유료 호출/클라우드 추적 없이 공개 자료만 처리하는 실험이다.
