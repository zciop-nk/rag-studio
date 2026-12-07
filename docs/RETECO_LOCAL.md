# RETECO 로컬 릴리스 실행

공식 자료: https://github.com/DataScienceUIBK/RETECO
및 https://huggingface.co/datasets/DataScience-UIBK/RETECO-SemEval2027

이 경로는 원본 문서 ID를 사용하는 별도의 디스크 기반 FTS5 검색 기준선이다.
Studio의 현재 RAG 그래프/임베딩 또는 주최 측 Lucene 기준선과 동일하지 않다.
공식 nDCG@10 채점 규칙을 적용하되 결과는 자체 실험이며 주최 측 검증 점수가 아니다.

## Windows PowerShell

저장소 루트에서 (Python 3.12, uv 설치 전제):

```powershell
uv sync --locked
# 사용자 명시 실행으로 공식 데이터셋을 내려받는다. 약 3.2GB 다운로드와 추가 색인 디스크 필요.
uv run hf download DataScience-UIBK/RETECO-SemEval2027 --repo-type dataset --local-dir C:\dev\reteco_data
uv run --no-sync python -m rag_studio.runtime.reteco_local --data C:\dev\reteco_data --out dist\reteco-iota-dev --subtrack 1a --split dev --domains iota
uv run --no-sync python -m rag_studio.runtime.reteco_local --data C:\dev\reteco_data --out dist\reteco-1a-dev --subtrack 1a --split dev
uv run --no-sync python -m rag_studio.runtime.reteco_local --data C:\dev\reteco_data --out dist\reteco-2a-current-dev --subtrack 2a --split dev
uv run --no-sync python -m rag_studio.runtime.reteco_local --data C:\dev\reteco_data --out dist\reteco-2a-history-dev --subtrack 2a --split dev --history
```

- 1a: 원 질문, 1b: 원 질문 + step instruction, 2a: 현재 턴/이력 비교.
  2c는 검색 결과만 생성하며 생성 답변 및 별도 생성 평가를 수행하지 않는다.
- train/dev만 허용한다. test 또는 숨은 정답은 다루지 않는다.
- 도메인별 JSONL 스트리밍 입력, 디스크 FTS5 색인, 최대 256개 고유 질의 토큰,
  TREC run 및 native scorer 결과. 도메인마다 임시 색인을 제거한다.
- 새 출력 폴더만 허용하여 기존 실행 결과를 덮어쓰지 않는다.
  완료 도메인별 report.json을 남기되 자동 재개는 지원하지 않는다.
- 문서 ID·qrels·task 및 run SHA-256, 분모·경고·시간 기록.
  선택 도메인이 있는 경우 부분 평가로 명시한다.
  릴리스 원본 전체 여부를 외부 인증하거나 공식 점수를 주장하지 않는다.
- 주최 측 starter_kit/score_runs.py의 --data/--runs/--subtrack/--split 인자로 결과를 독립 대조할 수 있다.
- 원본 자료는 저장소에 커밋하지 않는다. 자료 라이선스 및 출처 준수.
- SQLite FTS5가 지원되는 Python 빌드가 필요하다. 실제 전체 릴리스 실행과 32GB PC 성능 검증은 아직 미완료.

## 반복 평가 가속 (STEP 26~27)

```powershell
uv run --no-sync python -m rag_studio.runtime.reteco_local --data C:\dev\reteco_data --out dist\reteco-fast-1a --subtrack 1a --split dev --cache C:\dev\reteco_index --workers 2
uv run --no-sync python -m rag_studio.runtime.reteco_local --data C:\dev\reteco_data --out dist\reteco-fast-1b --subtrack 1b --split dev --cache C:\dev\reteco_index --workers 2
```

- cache 옵션은 신뢰하는 로컬 디렉터리만 사용. 원본 SHA-256, SQLite 버전,
  ID 필드, 색인 스키마 버전으로 키를 구성하고 완성된 색인만 원자적으로 게시한다.
  캐시 DB 해시와 문서 수가 불일치하면 실패한다. 손상된 키 디렉터리는
  실행 종료 후 사용자가 삭제하고 새로 구축한다.
- cache 미지정 시 기존 임시 색인 방식 유지. 디스크 여유 공간을 확인하고
  전체 자료는 1~2 worker부터 시작. 최대 4, 기본 1로 제한한다.
  캐시 자동 삭제·용량 제한은 아직 구현하지 않았다.
- report에 색인 재사용 여부, 색인/검색 소요 시간을 분리 기록한다.
  stderr로 완료 도메인 진행률을 출력하고 stdout 최종 JSON 형식을 유지한다.
- 각 도메인은 독립 SQLite 연결, 공식 native scorer는 프로세스 내 직렬화.
  동시 실행 간 입력 파일과 캐시 파일을 수정하지 않는다.
- 대표 실제 데이터 CI에서 1a→1b 및 2a current→history 색인 재사용과
  독립 공식 scorer 검증을 수행한다. 전체 규모 속도 향상은 별도 실측 필요.
- 도메인 자동 재개, CI 장기 캐시, FAST/STANDARD/FULL 범용 평가 정책은 후속 작업.

## STEP 28: 평가 범위와 중단 후 재개

```powershell
# FAST: 네트워크·모델 호출 없는 RETECO 및 맥락/시간 추론 회귀
uv run --no-sync python scripts/reteco_validate.py --scope fast --out dist\fast-01
# STANDARD: IOTA/Drones 실제 공개 자료와 공식 scorer 대조
uv run --no-sync python scripts/reteco_validate.py --scope standard --data C:\dev\reteco_downloads --official C:\dev\RETECO --out dist\standard-01 --cache C:\dev\reteco_index --workers 2
# FULL: 13 TEMPO + 11 RECOR 도메인
uv run --no-sync python scripts/reteco_validate.py --scope full --data C:\dev\reteco_downloads --official C:\dev\RETECO --out dist\full-01 --cache C:\dev\reteco_index --workers 2
# 동일 명령에 --resume 추가: 완료 도메인 재사용, 공식 scorer 다시 대조
uv run --no-sync python scripts/reteco_validate.py --scope full --data C:\dev\reteco_downloads --official C:\dev\RETECO --out dist\full-01 --cache C:\dev\reteco_index --workers 2 --resume
```

- 원본 다운로드는 데이터셋 commit SHA별 디렉터리에서 Hugging Face의
  파일 재사용 기능을 이용한다. --revision으로 정확한 SHA를 지정할 수 있다.
  대표 데이터 CI는 동일 revision 캐시를 사용하며 전체 자료는 CI 장기 캐시에 넣지 않는다.
- 재개 시 이전 summary의 데이터셋 revision 및 공식 scorer Git commit이 일치해야 한다.
  필요한 경우 공식 저장소를 이전 commit으로 checkout한다.
- 로컬 report의 평가 조건·입력 SHA·SQLite 및 scorer 버전이 일치해야 한다.
  완료된 TREC 파일의 SHA가 일치하면 건너뛰고 손상/누락이면 해당 도메인 재실행.
  원본 또는 설정 변경 시 새로운 출력 폴더를 사용한다.
- 실행 중 다른 프로세스의 동일 출력 경로 사용을 차단한다.
  강제 종료로 .evaluation.lock 또는 .validation.lock이 남으면 실제 프로세스가
  종료됐는지 확인 후에만 삭제한다. report 생성 전 중단된 빈 case 디렉터리는
  확인 후 제거하고 재개한다. 체크포인트는 신뢰하는 로컬 경로에서만 사용한다.
- GitHub Actions 실행 간 체크포인트 자동 복원은 아직 지원하지 않는다.
  대표 CI에 raw TREC와 report를 업로드하며 full은 별도 실행한다.
- FAST는 대표 회귀 테스트이지 전체 일반 CI의 대체가 아니다. 코드 변경 영향의 자동
  판정·범용 RAG 그래프 실행기·ETA는 후속 작업이다.

## STEP 29: 전체 공개 DEV 분산 평가

새 워크플로 `RETECO sharded public dev evaluation`은 공식 데이터 릴리스 및
공식 채점기 커밋을 먼저 고정하고, 전체 도메인 목록을 확인한 뒤 24개 독립 작업으로
평가한다. 최대 6개 작업이 병렬 실행되며, 각 작업은 해당 도메인의 두 평가에서
동일한 로컬 FTS5 색인을 재사용한다. 기존 순차 평가와 검색 및 점수 정의는 동일하다.

- 도메인별 색인 준비/완료와 검색 문항 진행 상황을 출력한다.
  SQLite가 진행 콜백을 호출할 때 장시간 검색 heartbeat도 출력한다.
- 작업별 90분 제한은 안전 상한이며 예상 완료 시간은 아니다.
- 실패한 작업만 다시 실행할 수 있다. 기존 성공 작업의 산출물은 유지하고
  재실행한 작업의 아티팩트는 덮어쓴다.
- 전체 집계 시 24개 도메인과 네 평가 케이스, 릴리스/채점기 일치,
  원본 TREC SHA-256 및 공식 채점 결과를 확인한다.
  누락·실패·손상된 결과가 하나라도 있으면 partial_scores=true 및 실패로 처리한다.
- 장시간 SQLite 내부 연산에서 콜백이 호출되지 않으면 heartbeat가 지연될 수 있다.
- 기존 #43 실행과 별도이며, 실제 전체 규모의 속도 향상은 실행 후 측정한다.

## history 장시간 지연 복구

기존 전체 분산 실행 47767914412의 완료된 23개 도메인 산출물과
원본 계획을 보존한다. 신규 복구 workflow는 원본 실행 head, 데이터 revision,
공식 scorer commit을 고정한다. history의 1a/1b 문항만 각각 6개 연속 구간으로
나누되 각 구간은 전체 history 코퍼스에서 검색한다. 문서를 분할하거나
평가 문항을 생략하지 않는다.

- FTS5 hidden rank로 top-k 후보를 선별한 뒤 점수/문서 ID 순위를 복원하며,
  동점이 k 경계에 걸리면 기존 SQL로 처리한다.
- 합성 동점 및 실제 IOTA 전체 DEV 질의의 순위·점수 일치 검증이 필요하다.
- 문항 파티션별 전체 입력 SHA와 run SHA, 문항 목록을 대조하고 원래 문항
  순서로 다시 결합한다. 공식 scorer와 대조한 history 결과만 기존 23개에 합친다.
- 모든 24개 도메인 산출물이 유효할 때만 전체 점수를 확정한다.
  원본 실행의 산출물 만료/누락 시 실패한다. 이 복구 workflow는 특정 실행에
  한정하며 일반 전체 평가 workflow는 명시 실행으로 전환한다.
- 작업 수 증가로 전체 runner 사용량은 늘 수 있다. 실제 벽시계 시간 개선은
  전체 복구 완료 후 판단한다.
