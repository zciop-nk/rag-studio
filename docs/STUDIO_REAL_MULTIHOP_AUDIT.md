# 실제 다중 근거 검색 감사: HotpotQA

출처: https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab/distractor
Yang et al., HotpotQA: A Dataset for Diverse, Explainable Multi-hop Question Answering (EMNLP 2018).
CC BY-SA 4.0. 공개 distractor validation 7,405개에서 질문 ID 해시 기준 128개를 고정 선택한다.
원문 및 정답 데이터는 저장소에 커밋하지 않는다. 원본 Parquet SHA256과 샘플 ID를 보고한다.

- 문항별 제공된 모든 문서(방해 문서 포함) 및 선택된 문항의 전체 문서를 합친 공통 corpus 두 환경.
- 공통 corpus는 fullwiki 전체 검색이 아니며, 공식 HotpotQA 점수가 아니다.
- BM25, 질문 분해, 오류 코드 적응, 명시 참조 다단계, 공통 corpus 실제 E5 hybrid 비교.
- 근거 제목을 이용해 해당 원문 문서 ID를 채점용으로만 매핑. 정답/근거로 검색 질의를 수정하지 않는다.
- 문서 근거 recall@3/5, 모든 근거 문서 검색 성공률@3/5, nDCG@5, 추가 검색 발동률,
  질문 유형별 점수 및 지연(p95), 기존 BM25 대비 하락 문항 수 보고.
- 추출 답변에 정답 문자열이 포함되는지는 yes/no를 제외한 보조 지표. QA 정확도나 의미 일치가 아님.
- 별도 API smoke는 알려진 근거가 포함된 32문서 이하, 8문항 이하로 업로드·검수·고정·평가·회귀를 검증.
  validation을 Studio dev로 매핑하며, 이 표본은 위 검색 성능과 구분한다.
- 비교 후보 고정. 자동 채택·유료 API·배포 없음. 공개 검증 표본이며 블라인드 평가 아님.
