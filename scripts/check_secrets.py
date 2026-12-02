"""비밀값·금지 파일 커밋 검사(CLAUDE.md 절대 규칙 8).

git에 추적되는 파일(또는 인자로 준 파일)에서 API 키·토큰·개인 키 패턴과
금지 파일(.env, *.db, 모델 가중치)을 찾는다. 하나라도 있으면 종료 코드 1.

사용: python scripts/check_secrets.py            (git ls-files 전체)
      python scripts/check_secrets.py 파일...
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))
from rag_studio.secret_patterns import ALLOW_FILE, ALLOW_LINE, FORBIDDEN, PATTERNS  # noqa: E402 — 표준 라이브러리만 쓰는 모듈

MAX_BYTES = 2_000_000


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True)
    return [p for p in out.stdout.decode("utf-8").split("\0") if p]


def scan(files: list[str]) -> list[str]:
    errs = []
    for f in files:
        norm = f.replace("\\", "/")
        if FORBIDDEN.search(norm) and not ALLOW_FILE.search(norm):
            errs.append(f"{f}: 커밋 금지 파일")
            continue
        p = Path(f)
        if not p.is_file() or p.stat().st_size > MAX_BYTES:
            continue
        data = p.read_bytes()
        if b"\0" in data[:4096]:
            continue
        for i, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            if ALLOW_LINE in line:
                continue
            for name, pat in PATTERNS.items():
                if pat.search(line):
                    errs.append(f"{f}:{i}: {name} 의심")
    return errs


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    errs = scan(argv or tracked_files())
    for e in errs:
        print(e)
    if errs:
        print(f"비밀값·금지 파일 {len(errs)}건", file=sys.stderr)
        return 1
    print("비밀 검사 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
