"""Start the production-shaped manual product with one public listen socket."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
API_PORT = 8000
OPENER = build_opener(ProxyHandler({}))
STOP = False


def stop_on_signal(_signal: int, _frame: object) -> None:
    global STOP
    STOP = True


def wait_ready(child: subprocess.Popen, port: int, path: str) -> bool:
    deadline = time.monotonic() + 45
    while child.poll() is None and not STOP and time.monotonic() < deadline:
        try:
            with OPENER.open(f"http://127.0.0.1:{port}{path}", timeout=2) as result:
                if result.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(0.25)
    return False


def main() -> int:
    signal.signal(signal.SIGINT, stop_on_signal)
    signal.signal(signal.SIGTERM, stop_on_signal)
    public_url = ROOT / "dashboard" / "supabase-project-url"
    expected_url = public_url.read_text().strip().rstrip("/")
    configured_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    if (
        not expected_url
        or configured_url != expected_url
        or not os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    ):
        print(
            "Not starting: set the Supabase server service key and use the same "
            "project URL for the frontend build and backend runtime.",
            file=sys.stderr,
        )
        return 1

    public_port = int(os.environ.get("PORT", "10000"))
    if public_port == API_PORT:
        print("PORT must differ from the private API port 8000.", file=sys.stderr)
        return 1

    children = []
    try:
        api = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", str(API_PORT),
                "--no-proxy-headers", "--no-server-header",
                "--header", "Cache-Control:private, no-store",
            ],
            cwd=ROOT / "backend",
        )
        children.append(api)
        if not wait_ready(api, API_PORT, "/health"):
            return 0 if STOP else 1
        # The browser's public connection settings are compiled into the build.
        # Do not pass any service credentials or other runtime secrets to Next.
        frontend_env = {
            "PATH": os.defpath,
            "HOSTNAME": "0.0.0.0",
            "PORT": str(public_port),
            "NODE_ENV": "production",
            "NEXT_TELEMETRY_DISABLED": "1",
        }
        node = shutil.which("node")
        if not node:
            print("Not starting: Node.js is missing.", file=sys.stderr)
            return 1
        frontend = subprocess.Popen(
            [node, "server.js"], cwd=ROOT / "dashboard", env=frontend_env
        )
        children.append(frontend)
        if not wait_ready(frontend, public_port, "/api/health"):
            return 0 if STOP else 1
        print("JobRadar dashboard and private API are ready.", flush=True)
        while not STOP and all(child.poll() is None for child in children):
            time.sleep(0.25)
        return 0 if STOP else 1
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    raise SystemExit(main())
