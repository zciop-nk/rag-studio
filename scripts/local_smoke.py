"""실제 빌드 UI + CLI + SQLite + worker + 재시작 지속성을 외부 서비스 없이 검증."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]


def wait_until(check: Any, timeout: float = 90) -> Any:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            result = check()
            if result:
                return result
        except httpx.TransportError:
            pass
        time.sleep(0.25)
    raise RuntimeError("로컬 smoke 대기 시간 초과")


def main() -> None:
    assert (ROOT / "frontend" / "dist" / "index.html").is_file()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="rs-local-") as temp, httpx.Client(base_url=url, timeout=15) as client:
        env = {
            **os.environ,
            "RAG_STUDIO_DATA_DIR": temp,
            "RAG_STUDIO_MODE": "vercel",
            "DATABASE_URL": "postgresql://localhost:1/not_used",
        }
        env.pop("VERCEL", None)

        def start() -> subprocess.Popen:
            return subprocess.Popen(
                [sys.executable, "-m", "rag_studio.cli", "--local", "--no-browser", "--port", str(port)],
                cwd=ROOT,
                env=env,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )

        def stopped() -> bool:
            with socket.socket() as sock:
                sock.settimeout(0.5)
                return sock.connect_ex(("127.0.0.1", port)) != 0

        def stop(process: subprocess.Popen) -> None:
            # Windows venv redirector may spawn the actual interpreter as a child.
            # Signal the entire console group, not just the launcher.
            if process.poll() is None:
                if os.name == "nt":
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    process.terminate()
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True)
                    else:
                        process.kill()
                    process.wait(timeout=10)
            wait_until(stopped, timeout=15)

        def data(method: str, path: str, **kw: Any) -> Any:
            response = client.request(method, "/api/v1" + path, **kw)
            response.raise_for_status()
            return response.json()["data"]

        def ready() -> Any:
            return data("GET", "/health")

        proc = start()
        try:
            health = wait_until(ready)
            assert health["mode"] == "local" and health["db"] == "sqlite"
            assert data("GET", "/auth/status")["authenticated"] is True
            assert client.get("/").status_code == 200
            assert "RAG Studio" in client.get("/").text
            pid = data("POST", "/projects", json={"name": "로컬 실행 검증", "template_id": "builtin-bm25"})["id"]
            base = f"/projects/{pid}"
            data("POST", base + "/sources", files={"files": ("local.txt", "연차 휴가 15일".encode())})
            wait_until(lambda: all(d["status"] == "parsed" for d in data("GET", base + "/sources")))
            data("POST", base + "/snapshots", json={})
            wait_until(lambda: data("GET", base + "/snapshots"))
            data("POST", base + "/pipelines/default/versions", json={})
            data("POST", base + "/indexes", json={})
            wait_until(lambda: any(i["status"] == "ready" for i in data("GET", base + "/indexes")))
            out = data("POST", base + "/pipelines/default:dry-run", json={"question": "연차 휴가"})
            assert out["status"] == "ok"
            assert any("15일" in c["text"] for stage in out["stages"] for c in stage["candidates"])
        finally:
            stop(proc)
        proc = start()
        try:
            wait_until(ready)
            assert data("GET", base)["name"] == "로컬 실행 검증"
            out = data("POST", base + "/pipelines/default:dry-run", json={"question": "연차 휴가"})
            assert out["status"] == "ok"
            assert any("15일" in c["text"] for stage in out["stages"] for c in stage["candidates"])
        finally:
            stop(proc)
    print("LOCAL_SMOKE PASS: SQLite, UI, worker, BM25, restart persistence, clean shutdown")


if __name__ == "__main__":
    main()
