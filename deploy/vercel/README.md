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
