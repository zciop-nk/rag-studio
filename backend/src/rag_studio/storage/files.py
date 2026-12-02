"""파일 저장 어댑터(ADR 0002). 모든 키는 projects/<pid>/… 아래로 강제한다(절대 규칙 5)."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path, PurePosixPath
from typing import Protocol

PID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class StorageError(Exception):
    code = "STORAGE_ERROR"


class PathEscapeError(StorageError):
    code = "PATH_ESCAPE"


class NotConfiguredError(StorageError):
    code = "STORAGE_NOT_CONFIGURED"


def project_key(pid: str, rel: str) -> str:
    """pid 범위 키를 만들고 경로 탈출(.., 절대 경로, 드라이브 문자, 역슬래시)을 막는다."""
    if not PID_RE.match(pid):
        raise PathEscapeError(f"잘못된 프로젝트 ID: {pid!r}")
    if not rel or "\\" in rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel) or "\x00" in rel:
        raise PathEscapeError(f"허용되지 않는 경로: {rel!r}")
    parts = rel.split("/")
    if any(p in ("..", ".", "") for p in parts) or PurePosixPath(rel).parts != tuple(parts):
        raise PathEscapeError(f"허용되지 않는 경로: {rel!r}")
    return f"projects/{pid}/{'/'.join(parts)}"


class FileStore(Protocol):
    def put(self, pid: str, rel: str, data: bytes) -> str: ...
    def get(self, pid: str, rel: str) -> bytes: ...
    def exists(self, pid: str, rel: str) -> bool: ...
    def delete(self, pid: str, rel: str) -> None: ...
    def list(self, pid: str, prefix: str = "") -> list[str]: ...


class LocalFileStore:
    """로컬 폴더. 쓰기는 임시 파일 → 원자적 rename(반쯤 쓴 파일 방지)."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, pid: str, rel: str) -> Path:
        p = (self.root / project_key(pid, rel)).resolve()
        base = (self.root / "projects" / pid).resolve()
        if base not in p.parents:
            raise PathEscapeError(f"프로젝트 폴더 밖 경로: {rel!r}")
        return p

    def put(self, pid: str, rel: str, data: bytes) -> str:
        p = self._path(pid, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return project_key(pid, rel)

    def get(self, pid: str, rel: str) -> bytes:
        return self._path(pid, rel).read_bytes()

    def local_dir(self, pid: str, rel: str) -> Path:
        """프로젝트 안 실제 폴더 경로(내보내기 패키지·새 venv 검증용). 로컬 저장소에만 있다."""
        p = self._path(pid, rel)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def exists(self, pid: str, rel: str) -> bool:
        return self._path(pid, rel).is_file()

    def delete(self, pid: str, rel: str) -> None:
        self._path(pid, rel).unlink(missing_ok=True)

    def list(self, pid: str, prefix: str = "") -> list[str]:
        base = self.root / "projects" / pid
        if not base.exists():
            return []
        out = []
        for p in base.rglob("*"):
            if p.is_file() and not p.name.startswith(".tmp-"):
                rel = p.relative_to(base).as_posix()
                if rel.startswith(prefix):
                    out.append(rel)
        return sorted(out)


class BlobFileStore:
    """Vercel Blob 어댑터 자리. 실제 연결은 STEP 14(소유자 Vercel 계정 연결 후).

    가짜 동작을 하지 않도록 토큰이 없으면 즉시 NotConfiguredError를 낸다.
    """

    def __init__(self, token: str | None = None) -> None:
        self.token = token or os.environ.get("BLOB_READ_WRITE_TOKEN")
        if not self.token:
            raise NotConfiguredError("Vercel Blob 토큰(BLOB_READ_WRITE_TOKEN)이 없어요 — STEP 14에서 연결합니다")
        raise NotConfiguredError("Vercel Blob 어댑터는 STEP 14에서 구현합니다")
