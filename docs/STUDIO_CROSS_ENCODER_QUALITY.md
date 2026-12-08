# STEP 54: 실제 신경망 재순위 품질 검증

기존 영어 공개 BEIR 두 도메인의 동일 corpus와 전체 개발 문항에서
E5 Hybrid 후보 상위 20개를 실제 MS MARCO MiniLM-L6-v2 ONNX Q8로 평가한다.
https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/tree/e746e4abf0750f080e1e996a20dfcb32482661f2

- 모델 revision 고정 및 다운로드 파일 SHA-256 기록. 유료 API 호출 없음.
- query/passage 쌍, 최대 256토큰, 배치 8, CPU 스레드 2. 실제 로그와 지연 측정.
- 상위 20개만 재순위하며 나머지 후보 및 후보 집합은 보존.
- baseline 0%, 순위 결합 25%/50% 및 순수 Cross-Encoder 100%.
  실제 모델 추론은 후보당 반복하지 않고 동일 점수로 순위 결합을 비교.
- 전체 검색 및 모델 추론 후에만 정답으로 채점, 독립 nDCG 일치 검증.
- 기존 공개 개발 split을 이미 측정했으므로 70/30 확인은 독립 blind test가 아니다.
- 튜닝 파티션에서 평균 개선 및 하락 문항 10% 이하 기준을 만족한
  후보만 확인 파티션에서 검사. 미달하면 기존 기준 유지. 자동 적용 없음.
- 영어 모델 실험이며 한국어 품질, UI 설정, 모델 설치/제거 및 독립 Export
  통합은 별도 검증이 필요하다. 이 PR은 실험용 로컬 runtime 및 실제 데이터 검사다.
