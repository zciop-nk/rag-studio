# 실제 자료 회귀 보호

기준 코드: ea297eb97641f4e47b1d193f1a961c95259d22cb (#57/#58 병합).
동일 CI runner에서 기존 runtime과 새 runtime을 별도 프로세스로 실행한다.
실제 모델 파일 및 공개 데이터 리비전/해시 동일성, 그래프 설정, 문항 집합을 검사한다.
NFCorpus DEV 324 / SciFact TRAIN 809: BM25, sparse hybrid, dense, E5 hybrid, tuned RRF, tuned Cross.
HotpotQA 고정 validation 128: BM25, 기존 분해, 적응, 명시 다단계, E5 hybrid.
누락된 그래프 또는 문항, 범위 밖 점수, top-k 순위 및 개별 지표 변화가 있으면 보호 검사 실패.
CPU/ONNX 순위 비결정성도 실패로 기록하며, 동일 runner의 기준 점수와 과거 실행 간 점수 차이는 구분한다.

## 실패한 실험 격리

이전 커밋 bbf03f9c3534961dc1adeb7c4986a76aaf3b990b에서 실행된 query.plan 실험은 HotpotQA 128문항에서
BM25 nDCG@5 0.715229 → 0.670395, E5 Hybrid 0.802651 → 0.748296으로 악화됐다.
각각 32문항 하락으로 채택 거부. Actions run 48008286470에 당시 실험 결과가 남아 있다.
제품 runtime, 노드 목록, 용어집 및 실험 실행 경로에서 제거했다. Git 이력은 보존한다.
RETECO 전체, 실제 시간/대화, 사용자 PC 및 유료 API 검증을 대체하지 않는다.
