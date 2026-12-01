# ADR 0010 · Vercel 접근 제어: Deployment Protection + 앱 소유자 세션

- 상태: 채택 (2026-12-01, STEP 00) · v3.1
- 근거: PLAN.md PART 11 'Vercel 보안', Vercel 공식 문서(2026-12-01 확인)

## 결정
- 1차: Vercel Authentication. 범위를 **All Deployments**로 설정한다. 기본값 Standard Protection은 프로덕션 도메인을 보호하지 않는다.
- 2차: 앱 소유자 세션. 소유자 암호 해시(argon2id)는 Vercel 환경 변수 `OWNER_PASSWORD_HASH`. 5회 실패 15분 잠금. 쿠키 HttpOnly·Secure·SameSite=Strict + CSRF 토큰.
- 로컬 모드의 무인증 경로는 Vercel 빌드에 포함하지 않는다(`AUTH_MODE=vercel_owner`).
- 패스키·TOTP·복구 코드, Tailscale·Caddy는 쓰지 않는다.

## 결과
- 스파이크: argon2-cffi Windows 설치·해시 검증 확인(core_backend).
- 미검증: 실제 Vercel 프로젝트에서 보호 범위 동작은 소유자 계정 연결 후 STEP 14에서 확인.
