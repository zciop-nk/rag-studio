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
