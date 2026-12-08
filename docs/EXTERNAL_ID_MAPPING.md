# External RAG candidate ID mapping

다른 RAG의 반환 후보 ID를 Studio locator로 명시 매핑한다.
사용자 원문을 먼저 가져온 뒤 검수한 정확한 locator를 JSON으로 설정한다.

- 후보 배열 경로: hits
- 후보 내부 ID 경로: source.id (문자열 ID 배열은 비움)
- ID 매핑: {"external-1":{"document_id":"doc_...","revision_id":"rev_...","page":null,"char_start":0,"char_end":100}}
- 기존 locator 응답은 매핑을 비워 기존 방식 유지.
- 미등록 ID, 다른 프로젝트/리비전, 범위 초과는 실패 처리한다.
  자동 근거 추정이나 문서 ID를 청크 ID로 해석하지 않는다.
- 문서 전체를 매핑한 검색 지표는 문서 수준으로만 해석한다.
- 사용자 질문 파일에는 정답이 포함되지 않는다.
- 독립 Python subprocess에서 서로 다른 신규 합성 자료 두 도메인의 실제 검색 결과를 만들고
  JSONL 가져오기, 동일 DEV 비교, 의도적 역순 후보에 대한 회귀 및 미등록 ID 차단을 검증한다.
  이는 실제 외부 프로그램 실행이지만 공개 외부 HTTPS 서비스나 유료 API 실측은 아니다.
