# 실제 답변 및 RETECO 보호 감사

STEP 59 후속 stacked PR. 제품 기본 설정을 변경하지 않는다.

- RETECO: 기존 고정 기준 ea297eb과 최신 runtime을 같은 runner에서
  동일 공개 dev iota/drones 원문, 4개 케이스(1a,1b,2a current/history), BM25/rerank/hybrid 12개 조합으로 비교.
  고정 공식 scorer revision 및 SHA, 구성, 입력 파일 SHA와 문항 집합이 같아야 한다.
  각 문항 top10 변경 또는 nDCG 하락 시 실패. 실제 시간/대화 데이터이지만 대표 도메인만 검사하며
  전체 24개 도메인, 실제 답변 추론 또는 공식 leaderboard 점수를 대신하지 않는다.
- HotpotQA: 기존 128문항에서 별도 고정 해시로 24문항 선택, 동일 E5 hybrid 상위 5개 근거를 두 프롬프트에 제공.
  실제 로컬 Ollama qwen2.5:1.5b CPU 호출 48회, 로컬 모델 digest 및 E5 파일 해시 기록.
  exact match/token F1(문장형 답변에 불리할 수 있음), 문서 단위 인용 precision/recall,
  모든 근거 검색/인용 여부, 오류/보류/응답, 문항별 하락, 지연 및 토큰 기록.
  인용 문서 정답 일치는 문장 의미의 근거 검증이나 환각률과 동일하지 않다.
  정답/근거는 검색·프롬프트에 주입하지 않고 평가에만 사용. 자동 채택 없음.
- 실제 사용자 PC·유료 API 호출·블라인드 평가 및 Cross-Encoder 독립 export는 미검증.
