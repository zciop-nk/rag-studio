# 로컬 릴리스 데이터·모델 카드

## D01 합성 사내 규정
- 출처: 앱 번들 sample_data의 직접 만든 가상 규정 6개·20문항. 실제 회사·개인과 관계없다. 평가 문항은 샘플에 고정된 근거 문장 locator를 사용한다. 검수 완료 처리 후 검색 평가. 실제 기업 성능으로 일반화 불가.
- 모델: BM25 Kiwi 토크나이저, k=1/5 후보, 평가 k=5 고정. 학습/외부 전송/유료 호출 없음.

## D02 NASA 공개 행성 수치의 파생 문서
- 출처: NASA NSSDCA Planetary Fact Sheet (Metric), https://nssdc.gsfc.nasa.gov/planetary/factsheet/index.html?authuser=0 ; 표 갱신 2026-11-13, 확인 2026-12-03.
- 8개 행성의 지름(km)과 공전 주기(일) 숫자만 사용한다. 원문 HTML·이미지 저장하지 않음. 공개 숫자 사실에서 한국어 문서를 프로그램으로 생성, 16문항 및 정답 locator는 동일 사실 문장에 연결. 단순 사실 검색 검증이며 독립 벤치마크가 아니다. NASA의 승인/공식 점수와 무관.
- 자료/문항 생성 코드는 scripts/release_smoke.py. 동일 평가 조건에서 검색 후보 비교, 선택 이유는 Recall@5가 실제로 높을 때만 후보 선택(동률 기본 유지). 자동 측정은 CI 보고서로 남긴다.

## 모델·기술 카드
| 구성 | 역할 | 준비 | 한계 |
|---|---|---|---|
| BM25 + Kiwi | 키워드 검색 | 설치 패키지, 0원 | 의미 검색/동의어 한계 |
| Hash | 회귀 fixture 벡터 | 개발 테스트 전용 | 모델 품질 아님 |
| ONNX multilingual-e5-small Q8 | 선택적 Dense | 명시적 다운로드/검증 | 실제 모델 추론·변환본 라이선스 미확인, bundled 기본 제외 |
| TF-IDF sparse / lexical rerank | 검색 보강 | 로컬 | 학습형 sparse/cross encoder 아님 |
| Extractive | 원문 발췌 | 로컬 | 생성 모델 답변 품질 아님 |
| Ollama / 외부 LLM | 선택적 생성 | 로컬 설치/키와 승인 | 실모델 품질 미측정, 유료 비용 추정 |
| Docling OCR | 선택적 OCR | 로컬 extra | 실제 한국어 OCR 품질 미측정 |

버전·정확한 라이선스는 lock, 기존 기술 스파이크 문서, 내보내기 패키지 의존성 목록 참조. 불명확한 변환 모델은 배포 파일에 넣지 않는다.
