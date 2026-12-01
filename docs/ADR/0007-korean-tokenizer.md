# ADR 0007 · 한국어 토큰화: Kiwi 기본, 문자 bigram 대체

- 상태: 채택 (2026-12-01, STEP 00)

## 결정
- BM25 토큰화 기본은 kiwipiepy. Kiwi를 쓸 수 없는 환경(설치 실패·Vercel 번들 문제)에서는 문자 bigram 토크나이저로 대체한다.
- 토크나이저 이름과 버전은 색인 메타(offline config)에 포함해 바뀌면 재색인을 요구한다.

## 대안
- Mecab-ko: Windows 설치가 어렵다 → 제외.

## 결과
- 스파이크: Windows Python 3.12에서 설치·'작년' 토큰 분리 확인(docs/spikes/README.md).
- 라이선스는 docs/spikes/licenses.json의 메타데이터·LICENSE 원문 첫 줄로 대조했다.
