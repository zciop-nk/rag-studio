# 실제 자료 회귀 보호와 선택형 복합 질의 계획

기준 코드: ea297eb97641f4e47b1d193f1a961c95259d22cb (#57/#58 병합).
동일 CI runner에서 기존 runtime과 새 runtime을 별도 프로세스로 실행.
실제 모델 파일 및 공개 데이터 리비전/해시 동일성, 그래프 설정, 문항 집합을 검사한다.
NFCorpus DEV 324 / SciFact TRAIN 809: BM25, sparse hybrid, dense, E5 hybrid, tuned RRF, tuned Cross.
HotpotQA 고정 validation 128: BM25, 기존 분해, 적응, 명시 다단계, E5 hybrid.
상위 10/5개 순위 및 각 문항 nDCG/recall(Hotpot all-support 포함)이 달라지면 보호 검사 실패.
평균 상승으로 하락 문항을 숨기지 않는다. 지연은 기록하되 동일 수치를 요구하지 않는다.
CPU/ONNX 순위 비결정성도 실패로 남겨 원인을 분리해야 하며 허용 오차로 숨기지 않는다.
기존 점수와 같은 runner의 기준 점수가 다를 수 있으므로 이 검사는 기존/신규 코드의 직접 비교다.

query.plan은 원 질문과 영어 표면형 개체/관계 단서를 최대 3개 질의로 검색하는 선택적 실험 노드.
문서 간 새로운 관계를 증명하거나 언어 모델 수준의 추론을 하는 기능은 아니다.
기존 구성의 기본 동작을 변경하지 않는다. 한국어 일반 질문은 그대로 유지한다.
HotpotQA BM25 및 Hybrid에 각각 연결하여 비교, 공개 validation을 70/30으로 재분할하고
평균 nDCG 증가, 모든 근거 성공률 비하락, 하락 문항 비율 10% 이내 조건을 양쪽에서 확인.
이 기준은 실험용이며 공식/독립 blind test가 아니다. 자동 채택 금지.
기존 CI의 Windows/Ubuntu/PG/설치본/브라우저/실제 로컬 모델 검사는 그대로 유지.
RETECO 전체 및 실제 시간/대화/사용자 PC/유료 API 검증을 대체하지 않는다.
