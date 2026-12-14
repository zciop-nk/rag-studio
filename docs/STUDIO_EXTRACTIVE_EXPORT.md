# STEP 98 독립 추출형 답변

기존 /query 검색 계약 유지. 원문 포함에 동의하고 answer.extractive를 연결한 구성에서만 /answer를 제공. 색인만 또는 LLM 구성은 명시 409, 외부 호출 없음. 기존 Studio와 동일 evidence 수집 및 동일 추출형 알고리즘/설정, history 연결, 기권 및 인용 청크 ID. 기존 부모 문맥의 앵커 인용 한계는 동일하며 원문 문자 좌표 독립 반환이나 LLM 생성은 미지원. 데이터 정책 미동의 변경 금지. manifest에 지원 능력 명시, 검증 fixture는 기존 final-test 제외 규칙 유지. 독립 검증은 실제 /answer 답변/상태/인용 ID 비교 추가.

공개 HotpotQA 16문항의 원문 문서를 실제 API 업로드·파싱·색인·질의 후 원문 동의 패키지를 새 폴더/venv에서 실행하고 실제 HTTP /answer 16문항과 Studio 결과를 비교. 이는 동등성이지 답변 정확도 보장은 아니다. 테스트 완료 전 통과 주장 금지.
