# ADR 0012 · UI 컴포넌트: 토큰 CSS + Radix 프리미티브 (Tailwind 미도입)

- 상태: 채택 (2026-12-01, STEP 02) · PLAN PART 10 '스타일·UI' 행(Tailwind + shadcn/ui, 검증 상태 '미검증')을 바꾼다
- 소유자 검토 필요: 기술 선택 변경이므로 docs/progress.md에 올렸다. 되돌리기는 컴포넌트 파일 단위로 가능하다.

## 맥락
- 절대 규칙 7: 색·글자 크기·간격은 design/tokens.css 토큰만 쓴다. CI의 `scripts/lint_tokens.py`가 CSS·인라인 스타일의 리터럴을 막는다.
- Tailwind 유틸리티 클래스(`p-4`, `text-sm`)는 CSS가 아니라 클래스 이름에 값이 숨어 있어 이 검사로 잡을 수 없다. 기본 테마를 비우고 토큰으로 다시 정의하면 가능하지만, 스타일 어휘가 두 벌(토큰 변수·Tailwind 클래스)이 된다.
- shadcn/ui의 핵심 가치는 "Radix 위에 코드를 소유"하는 것이고, 이는 Tailwind 없이도 얻을 수 있다.

## 결정
- 기본 컴포넌트는 `frontend/src/components/`에 직접 소유한다: Button, IconButton, TextField, SelectField, Checkbox, Badge, Card, EmptyState, Segmented, Notice, Modal(Radix Dialog), Menu(Radix DropdownMenu), Toast — 12종 이상.
- 접근성이 까다로운 것(대화상자 포커스 가두기·Esc, 메뉴 키보드)은 Radix 프리미티브를 쓴다.
- 스타일은 `styles/base.css`·`styles/ui.css`의 일반 CSS + 토큰 변수만 쓴다. 토큰 검사가 그대로 강제한다.
- 글꼴: Pretendard(OFL)를 npm 패키지로 번들(동적 서브셋).

## 결과
- 검증: E2E(axe 치명 0, 1280·1440·1920 가로 넘침 0, keep-all, Pretendard 적용)·단위 테스트·토큰 검사 통과.
- 대가: shadcn 컴포넌트를 복사해 쓸 수 없어 표·캔버스 주변 컴포넌트는 직접 만든다(STEP 04·06).
