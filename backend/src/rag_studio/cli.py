"""`rag-studio` 명령: DB 마이그레이션 후 127.0.0.1:8765에서 앱을 띄우고 브라우저를 연다."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

from .settings import Mode, Settings
from .storage.migrate import upgrade


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="rag-studio", description="RAG Studio 로컬 실행")
    ap.add_argument("--no-browser", action="store_true", help="브라우저를 열지 않음")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--local", action="store_true", help="클라우드 DB 환경 변수를 무시하고 로컬 SQLite로 실행")
    ap.add_argument("--migrate-only", action="store_true", help="DB 마이그레이션만 실행")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    overrides: dict[str, object] = {"port": args.port} if args.port is not None else {}
    if args.local:
        overrides.update(mode=Mode.LOCAL, database_url="", host="127.0.0.1", run_worker=True)
    settings = Settings.from_env(**overrides)
    if not 1 <= settings.port <= 65535:
        ap.error("포트는 1~65535 사이여야 해요")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    upgrade(settings.database_url)
    if args.migrate_only:
        print(f"마이그레이션 완료 ({'SQLite' if settings.is_sqlite else 'PostgreSQL'})")
        return

    import uvicorn

    from .app import create_app

    url = f"http://{settings.host}:{settings.port}/"
    print(f"RAG Studio: {url}  (데이터 폴더: {settings.data_dir})")
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
