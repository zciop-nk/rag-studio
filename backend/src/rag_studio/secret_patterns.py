"""비밀값·금지 파일 패턴(CLAUDE.md 절대 규칙 8). 표준 라이브러리만 쓴다.

scripts/check_secrets.py(저장소 검사)와 내보내기 패키지 검사가 같은 규칙을 쓴다.
"""

from __future__ import annotations

import re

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


def scan_line(line: str) -> list[str]:
    """한 줄에서 찾은 비밀 패턴 이름들. 의도된 가짜 값 표시가 있으면 빈 목록."""
    if ALLOW_LINE in line:
        return []
    return [name for name, pat in PATTERNS.items() if pat.search(line)]


def forbidden_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    return bool(FORBIDDEN.search(norm)) and not ALLOW_FILE.search(norm)
