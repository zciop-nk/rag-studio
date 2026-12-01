"""디자인 토큰 강제 검사(CLAUDE.md 절대 규칙 7, PLAN PART 07 '강제 규칙').

design/tokens.css 밖에서 다음을 쓰면 실패한다.
- 색 리터럴: #hex, rgb()/rgba()/hsl()/hsla(), 이름 색(red 등 주요 값)
- 글자 크기·줄 높이·간격·모서리의 px/rem/em 숫자 리터럴 (var(--…)만 허용, 0은 허용)
- TSX/TS 인라인 스타일의 같은 속성 숫자·색 리터럴

사용: python scripts/lint_tokens.py <폴더 또는 파일>...   (위반 시 종료 코드 1)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CSS_PROPS = (
    "font-size|line-height|margin|margin-top|margin-right|margin-bottom|margin-left|margin-block|margin-inline|"
    "padding|padding-top|padding-right|padding-bottom|padding-left|padding-block|padding-inline|"
    "gap|row-gap|column-gap|border-radius|letter-spacing"
)
COLOR_PROPS = "color|background|background-color|border-color|outline-color|fill|stroke|box-shadow|border"
JS_PROPS = (
    "fontSize|lineHeight|margin|marginTop|marginRight|marginBottom|marginLeft|padding|paddingTop|paddingRight|"
    "paddingBottom|paddingLeft|gap|rowGap|columnGap|borderRadius|letterSpacing"
)
JS_COLOR_PROPS = "color|background|backgroundColor|borderColor|fill|stroke"

HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
FUNC_COLOR = re.compile(r"\b(?:rgba?|hsla?)\s*\(")
NAMED = re.compile(r"(?<![\w-])(?:red|blue|green|black|white|gray|grey|orange|yellow|purple|pink)(?![\w-])", re.I)
CSS_DECL = re.compile(rf"(?<![\w-])({CSS_PROPS})\s*:\s*([^;}}]+)")
CSS_COLOR_DECL = re.compile(rf"(?<![\w-])({COLOR_PROPS})\s*:\s*([^;}}]+)")
NUM_LITERAL = re.compile(r"(?<![\w-])(?!0(?:px|rem|em)?\b)\d*\.?\d+(?:px|rem|em)\b")
JS_DECL = re.compile(rf"\b({JS_PROPS})\s*:\s*(['\"][^'\"]*['\"]|-?\d+(?:\.\d+)?)")
JS_COLOR = re.compile(rf"\b({JS_COLOR_PROPS})\s*:\s*['\"]([^'\"]*)['\"]")
UNITLESS_OK = {"line-height", "lineHeight"}

TOKENS_FILE = "tokens.css"


def strip_css_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def check_css(path: Path, text: str) -> list[str]:
    errs = []
    text = strip_css_comments(text)
    for i, line in enumerate(text.splitlines(), 1):
        for m in CSS_DECL.finditer(line):
            prop, val = m.group(1), m.group(2)
            if NUM_LITERAL.search(val):
                errs.append(
                    f"{path}:{i}: {prop}에 숫자 리터럴 '{val.strip()}' — var(--fs-*/--lh-*/--space-*/--radius*) 사용"
                )
            elif prop == "line-height" and re.fullmatch(r"\s*\d*\.?\d+\s*", val):
                errs.append(f"{path}:{i}: line-height 숫자 '{val.strip()}' — var(--lh-*) 사용")
        for m in CSS_COLOR_DECL.finditer(line):
            val = m.group(2)
            if HEX.search(val) or FUNC_COLOR.search(val) or NAMED.search(val):
                errs.append(f"{path}:{i}: {m.group(1)}에 색 리터럴 '{val.strip()}' — var(--color-*) 사용")
    return errs


STYLE_OBJ = re.compile(r"style=\{\{(.*?)\}\}", re.S)


def check_js(path: Path, text: str) -> list[str]:
    """TS/TSX는 인라인 스타일 객체(style={{…}}) 안만 검사한다 — 라이브러리 옵션(padding: 0.1 등)은 CSS가 아니다."""
    errs = []
    for sm in STYLE_OBJ.finditer(text):
        line_no = text.count("\n", 0, sm.start()) + 1
        body = sm.group(1)
        for m in JS_DECL.finditer(body):
            prop, val = m.group(1), m.group(2).strip("'\"")
            if "var(--" in val or val in ("0", "auto", "inherit"):
                continue
            if re.fullmatch(r"-?\d+(\.\d+)?", val) or NUM_LITERAL.search(val):
                errs.append(f"{path}:{line_no}: 인라인 {prop}: {m.group(2)} — 토큰 변수 사용")
        for m in JS_COLOR.finditer(body):
            val = m.group(2)
            if HEX.search(val) or FUNC_COLOR.search(val) or NAMED.fullmatch(val.strip()):
                errs.append(f"{path}:{line_no}: 인라인 {m.group(1)} 색 리터럴 '{val}' — var(--color-*) 사용")
    return errs


def lint(paths: list[Path]) -> list[str]:
    errs: list[str] = []
    files: list[Path] = []
    for p in paths:
        files += [p] if p.is_file() else [f for f in p.rglob("*") if f.suffix in {".css", ".ts", ".tsx"}]
    for f in sorted(files):
        if f.name == TOKENS_FILE or "node_modules" in f.parts or f.name.endswith(".test.tsx"):
            continue
        text = f.read_text(encoding="utf-8")
        errs += check_css(f, text) if f.suffix == ".css" else check_js(f, text)
    return errs


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if not argv:
        print("사용: python scripts/lint_tokens.py <경로>...", file=sys.stderr)
        return 2
    errs = lint([Path(a) for a in argv])
    for e in errs:
        print(e)
    if errs:
        print(f"토큰 위반 {len(errs)}건", file=sys.stderr)
        return 1
    print("토큰 검사 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
