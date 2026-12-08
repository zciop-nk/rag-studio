# STEP 35~36: RETECO 외 데이터 일반화 검증

- BEIR 공식 배포 ZIP: NFCorpus dev, SciFact train (개발용; 공식 test 아님).
  https://github.com/beir-cellar/beir/wiki/Datasets-available
- 원본 archive의 공개 MD5 및 SHA-256 확인, 원본 corpus JSONL/queries JSONL/qrels TSV 직접 변환.
  임의 문서 누락·gold 근거 누락·중복 ID·평가 split 혼합 차단. ZIP 파일 추출 없음.
- 실제 Studio 엔진의 BM25, 기존 coverage rerank, rank_blend rerank,
  BM25+TF-IDF RRF, E5 dense, BM25+E5 RRF 비교. 동일 문서·질문·qrels.
- 기존 lexical coverage는 그대로 유지하고 rank_blend를 명시 선택할 수 있다.
  검색 순위와 핵심어 포함률 순위를 가중 reciprocal rank로 결합한다.
  캐시 키에 strategy/weight를 포함한다. 개선을 보장하거나 자동 적용하지 않는다.
- nDCG@10은 pytrec_eval와 독립 계산 일치 검증, Recall@10/MAP@10/p95 및
  문항별 기존 BM25 대비 상승·하락·동일과 단계별 gold 위치 기록.
- 각 후보의 실제 E5 모델 ID/revision/dim, archive SHA, 그래프 설정 저장.
  실제 사용자 업로드 및 API 흐름은 별도 테스트이며 이 공개 검증은 직접 graph 실행이다.
- 사용자 유료 API, 배포, 새로운 모델 제공자 연동은 이 단계에서 실행하지 않는다.
  임베딩 여러 모델 비교가 아니라 한 실제 모델과 lexical/sparse 비교이다.
- 이 결과만으로 타 도메인 답변 품질·복합 시간 추론·최종 test 성능을 보장하지 않는다.

API smoke는 고정 순서로 선택한 질문의 알려진 관련 문서를 포함한 최대 32문서 검증이다.
이는 입출력 연결 검증이며 표본 성능은 편향되어 있으므로 전체 corpus 점수와 비교하지 않는다.
API smoke 실패 시에도 전체 검색 실측 결과를 보존하고 최종 gate는 실패 처리한다.

공식 ZIP 배포 서버 연결 실패에 대비해 기본 CI 입력은 BEIR의 Hugging Face 고정 리비전 Parquet/TSV로 변경한다.
원본 ZIP 모드도 유지하며, 두 입력 경로가 바이트 동일하다고 주장하지 않는다. 실제 입력 해시와 리비전을 보고한다.
PyArrow는 CI 벤치마크 전용 고정 추가 의존성으로 core 프로젝트 의존성은 변경하지 않는다.

## 실제 개발 검증 결과 (2026-12-08)

run 47960573115, commit 18930cc: NFCorpus DEV 324, SciFact TRAIN 809 문항,
각 6개 후보 독립 nDCG 일치. 두 자료 각각 실제 32문서/8문항 업로드·평가·회귀 API 성공.

| 후보 | NFCorpus nDCG@10 | SciFact nDCG@10 |
|---|---:|---:|
| BM25 | .268063 | .668619 |
| Coverage | .247208 | .570796 |
| Rank blend | .260497 | .638464 |
| Sparse hybrid | .268130 | .667122 |
| E5 dense | .299127 | .675754 |
| E5 hybrid | .309050 | .704331 |

E5 hybrid가 두 데이터에서 평균은 가장 높지만 각각 61/78문항의 nDCG 하락이 남는다.
P95 검색은 BM25 3.14/6.99ms 대비 E5 hybrid 33.65/35.87ms (해당 CI 환경).
Rank blend는 coverage보다 좋지만 BM25보다 낮으므로 자동 적용하지 않는다.
이 결과는 학습/개발 공개 split이며 blind test나 범용 성능 보증이 아니다.

수정 커밋 5f0befd의 두 BEIR 재검증도 성공(run 47964104978). 일반 CI는 해당 커밋에서 조회되지 않아 병합 전 별도 확인한다.
