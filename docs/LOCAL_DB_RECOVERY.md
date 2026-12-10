# 기존 로컬 DB 0011 복구
사용자 관측: 0012가 budget_reservations에 evaluation_id를 추가하려다 테이블 없음으로 실패. 기존 DB 실물은 검사하지 않았으므로 원인 확정 금지.
서버를 종료한 후 대상 데이터 폴더를 확인하고 다음 명령을 실행한다.
```powershell
$env:RAG_STUDIO_DATA_DIR = "C:\dev\rag-studio\runtime"
uv run rag-studio --local --recover-legacy-db
```
SQLite backup API로 WAL 포함 일관 복사본을 생성한다. 원본 app.db와 문서 파일은 수정하지 않는다. 0011 스탬프 및 두 원장 테이블 전체 누락, 사용량 기록 없음, 양수 예산 없음 조건일 때만 복사본에 원래 0011 DDL을 실행하고 head까지 이관한다. 복구 실패 시 원본은 그대로 유지한다. 복사본 자동 교체 금지. 다른 스키마, 비용 이력, 부분 누락은 별도 진단 필요. 실제 기존 DB 확인 및 복사본 검증 후 별도 교체 절차를 결정한다.
