# ADR 0005 · 정답 근거는 원문 locator로 저장

- 상태: 채택 (2026-12-01, STEP 00)
- 근거: PLAN.md PART 09 'gold 매핑 규칙', CLAUDE.md 절대 규칙 4

## 결정
- `Locator(document_id, revision_id, page, char_start, char_end)` — 리비전 정규화 텍스트 기준, 끝 오프셋 제외.
- gold ↔ 검색 후보 매핑은 같은 리비전에서 1자 이상 겹치면 찾은 것으로 본다(기본). 임계 비율(gold 길이 대비)은 설정 가능.
- 청크 ID는 gold로 저장하지 않는다. 청킹을 바꾸면 매핑만 다시 계산한다.

## 결과
- 계약 테스트: 1자 겹침·끝 경계·다른 리비전·비율 임계·역전 범위 거부.
- 파서는 모든 Block에 locator를 붙여야 한다(STEP 03 완료 조건 '역추적 100%').
