"""비밀값·금지 파일 커밋 검사(CLAUDE.md 절대 규칙 8).

git에 추적되는 파일(또는 인자로 준 파일)에서 API 키·토큰·개인 키 패턴과
금지 파일(.env, *.db, 모델 가중치)을 찾는다. 하나라도 있으면 종료 코드 1.

사용: python scripts/check_secrets.py            (git ls-files 전체)
      python scripts/check_secrets.py 파일...
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "OpenAI 키": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}"),
    "Anthropic 키": re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    "GitHub 토큰": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"),
    "AWS 액세스 키": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API 키": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "Hugging Face 토큰": re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    "Vercel 토큰": re.compile(r"\bvercel_blob_rw_[A-Za-z0-9_]{20,}"),
    "개인 키": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "Slack 토큰": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "비밀번호가 든 DB URL": re.compile(r"\b(?:postgres(?:ql)?|mysql)(?:\+\w+)?://[^:\s/]+:[^@\s/]{3,}@"),
}
FORBIDDEN = re.compile(
    r"(^|/)\.env(\..+)?$|\.db$|\.db-wal$|\.sqlite3?$|\.(onnx|safetensors|pt|pth|ckpt|gguf)$|(^|/)models/"
)
ALLOW_FILE = re.compile(r"(^|/)\.env\.example$")
ALLOW_LINE = "check-secrets: allow"  # 테스트 fixture 등 의도된 가짜 값 표시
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
