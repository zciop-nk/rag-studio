# ADR 0008 · 로컬 임베딩과 벡터 저장

- 상태: 채택 (2026-12-01, STEP 00)

## 결정
- 로컬 임베딩: sentence-transformers(PyTorch CPU 빌드). 기본 모델 multilingual-e5-small(384차원), 고품질 선택지 bge-m3.
- 임베딩 캐시 키 = (content_hash, model_id, model_revision). Index에 model_id·revision·dim·offline config hash를 저장하고 실행 전 비교해 불일치면 차단한다.
- 벡터 검색: 10만 청크 이하는 NumPy 정확 검색(결정적), 규모가 크면 LanceDB. Vercel은 pgvector(ADR 0002).

## 결과
- 스파이크: LanceDB 상위 5개가 NumPy 정확 검색과 같음을 확인. sentence-transformers 설치 크기·로딩 시간은 docs/spikes/README.md.
- bge-m3의 CPU 처리 시간은 아직 미측정(모델 2GB 이상) — STEP 04에서 실측해 ST05 문구를 교체한다.
