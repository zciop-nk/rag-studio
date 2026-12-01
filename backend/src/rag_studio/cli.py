"""`rag-studio` 명령: DB 마이그레이션 후 127.0.0.1:8765에서 앱을 띄우고 브라우저를 연다."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

from .settings import Settings
from .storage.migrate import upgrade


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="rag-studio", description="RAG Studio 로컬 실행")
    ap.add_argument("--no-browser", action="store_true", help="브라우저를 열지 않음")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--migrate-only", action="store_true", help="DB 마이그레이션만 실행")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    overrides = {"port": args.port} if args.port else {}
    settings = Settings.from_env(**overrides)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    upgrade(settings.database_url)
    if args.migrate_only:
        print(f"마이그레이션 완료: {settings.database_url.split('@')[-1]}")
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
