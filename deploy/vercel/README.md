# STEP14 소유자 전용 Vercel 배포

이 PR은 실제 Vercel 배포를 수행하지 않는다. 계정·과금·환경 변수는 소유자만 설정한다.

1. 로컬에서 `uv run python deploy/vercel/prepare.py ../rag-studio-vercel-stage`를 실행한다.
2. 새 스테이징 디렉터리를 Vercel 프로젝트에 연결하고 Vercel Authentication **All Deployments** 적용 여부를 직접 확인한다.
3. Neon Postgres의 연결 URL을 환경 변수로 설정하고 로컬의 잠금된 환경에서 해당 DB에 마이그레이션을 수행한다. 기존 DB는 먼저 별도 백업.
4. Private Blob 연결. `DATABASE_URL`, `OWNER_PASSWORD_HASH`(Argon2id), `BLOB_READ_WRITE_TOKEN`, `CRON_SECRET`, `UPLOAD_SIGNING_SECRET`(32자 이상 독립 비밀)을 Vercel 환경에 설정. 비밀을 커밋·채팅·로그에 붙이지 않는다.
5. 소유자 암호 로그인/로그아웃·세션 철회·CSRF·휴대폰 읽기 전용을 확인하고, 비인증 curl이 차단되는지 확인한다.
6. 로컬 .rsproj를 ST11에서 가져온다(32 MiB 제한, 5분 서명 URL, size/SHA256 확인). 실제 Dense 모델은 서버 모델 revision이 일치하지 않으면 model_missing 상태로 차단한다. 현재 원격 모델 설치는 별도 미구현.
7. DB 백업 크론은 UTC 18시, Private Blob에 3일치 논리 백업 보관. Blob 원본/색인은 별도 원격 파일에 존재. 완전 복원 검증은 아직 없음.

## 구현 범위 및 남은 게이트
- 검색 평가의 한 문항씩 체크포인트 저장·재개는 탭 수동 호출 경로. Queue/Workflow 연계, 원격 색인/최적화 및 실제 300초 초과 검증은 미완료. 원격 미지원 작업은 명시적으로 거부한다.
- Blob/Neon 실제 연결, 서명 URL 브라우저 전송, 배포 보호·크론 실호출, 모바일 실기, 임베더 모델/번들 크기 실측 필요.
- 사용량 DB/Blob 크기는 추정치, Active CPU는 미측정. 70/90% 경고는 추정치 기준. 클라우드 대시보드가 실제 한도의 권위 있는 출처.
- 임시 업로드 레코드/Blob 정리와 크래시 복구, 백업 전체 복원, 실제 비용 검증은 추가 필요.
- Python 추가 의존성은 requirements-extra.txt 직접 핀. 스테이징 전체 전이 의존성 및 Node lock 생성/빌드 검증 필요.

공식 참고: https://vercel.com/docs/vercel-blob/vercel-signed-urls , https://vercel.com/docs/deployment-protection , https://vercel.com/docs/cron-jobs

### 3차 리뷰 보강
- DB 백업은 UTC 타임스탬프별 파일로 저장해 같은 날 재시도해도 기존 파일을 덮어쓰지 않는다. pg advisory lock으로 크론 동시 실행 직렬화, 해시 확인 뒤 latest 변경 및 최신 3세대 보존. 메타데이터 백업에는 pgvector 파생 색인이 직접 포함되지 않으므로 복원 시 Blob의 색인 파일에서 재구성 필요(복원 리허설 미완료). 비밀 패턴 검출 시 백업 실패 처리.
- 지원되지 않는 원격 자료 수집/샘플은 파일 저장 전 거부한다. 원격 SSE 대신 폴링을 강제하고 취소 시 완료 문항의 부분 리포트 및 종료 시각을 보존한다. 실제 Vercel Queue 및 배포 검증은 여전히 미완료.

### 4차 리뷰 보강
- CI 46847554379: PostgreSQL 405 passed/1 skipped, Windows/Linux 프론트 각 12, E2E 35, 비밀 검사 및 Ruff 182 파일 통과. SQLite 양 환경 Pyright의 possibly unbound 테스트 변수 수정.
- 평가 문항 저장 직후 커밋 전 예외를 주입해 실제 DB 롤백·재개와 중복 방지를 검증하는 회귀 테스트 추가(실제 Vercel 타임아웃 검증은 아님). 원격 취소/진행은 같은 Job 행 잠금으로 직렬화.
- 백업 세대는 검증 완료된 manifest 목록에만 포함하고 실패 파일은 최선 노력 삭제. 성공 3세대 보관 및 실패 후 기존 파일 보존 테스트. 삭제 자체 실패나 인스턴스 강제 종료로 생긴 고아 파일은 여전히 운영 점검 필요.
- 업로드 완료 응답 유실 시 현재 화면에서 동일 ticket으로 finish 재시도. 브라우저 새로고침 이후 ticket 복구 및 실 SDK 호출은 미검증.

### 로컬 우선 보강
- 루트 README의 setup/start-local.ps1 및 --local로 Vercel 설정과 분리해 SQLite 실행. 설치 후 재실행은 네트워크 없이 가능. Windows/Linux 실제 CLI smoke를 CI에 추가.
- 명시적 실행 버튼으로 열린 탭이 한 문항씩 순차 호출, 일시 정지·네트워크 실패 후 자동 추가 호출 없음. Queue/Workflow 실제 연동은 미검증이며 배포 환경에서 별도 확인. 원격 LLM 호출은 SSRF·비용 경계가 검증되기 전 차단, 로컬은 기존대로 지원.
- 로컬 파일 기반 Blob SDK fixture 및 실제 PostgreSQL에서 인증·크기/해시·동일 ticket 재시도·가져온 pgvector 검색 순위를 검증하는 통합 테스트 추가. 실제 Blob SDK/서명 URL 네트워크 및 Vercel 계정은 여전히 별도 확인.

### 선택적 경량 ONNX 배포
- 로컬 모델 라이브러리에서 설치·검증한 경우에만 `uv run python deploy/vercel/prepare.py ../rag-studio-vercel-stage --model-dir runtime/models`로 모델 파일 2개와 manifest를 스테이징할 수 있다. 150 MiB 모델 파일 상한 및 SHA-256 검증. 미지정 시 모델 없음, BM25 또는 명시적 Hash 테스트만 사용. 번들 내 모델이 있어도 실제 추론·전체 함수 500MB 크기는 아직 실측해야 한다. 앱 모델 UI는 원격에서 읽기 전용.
- 모델 파일·OCR/PyTorch 계열은 Git에 추가하지 않는다. 배포 스테이징은 별도 폴더이며 `.env` 등을 넣지 않는다. 실제 Vercel 배포는 소유자 확인 필요.

### 원격 메타데이터를 새 로컬 폴더로 복구
- `uv run python deploy/vercel/recover_local.py ../rag-studio-recovered` (Private Blob SDK 추가 설치 및 소유자가 BLOB_READ_WRITE_TOKEN 설정한 환경). 기존 폴더/DB와 Blob을 변경하지 않는다. 최신 백업 SHA-256과 스키마·원문 해시·스냅샷·필수 색인 파일·SQLite 무결성을 검사하며 새 폴더에 복구한다. `RAG_STUDIO_DATA_DIR`에 해당 폴더를 지정하고 --local로 실행한다.
- 원격 메타데이터 + 현재 Blob 파일에 기반하므로 삭제된 Blob의 과거 버전 및 색인 바이트의 과거 해시는 복구할 수 없다. 인증 세션 및 독립 실행 내보내기 패키지 제외, 설치 모델은 로컬에서 다시 준비, 기존 실행 이력은 재실행 금지. 전체 Neon 재해 복원과 실제 Blob 실연결은 별도 검증 필요.
