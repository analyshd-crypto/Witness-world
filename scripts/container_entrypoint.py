from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
GATEWAY = APP_ROOT / "bin" / "witness-world-gateway"
SHUTDOWN = threading.Event()


def stop_signal(_signum: int, _frame: object) -> None:
    SHUTDOWN.set()


def stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def main() -> int:
    signal.signal(signal.SIGTERM, stop_signal)
    signal.signal(signal.SIGINT, stop_signal)

    subprocess.run(
        [sys.executable, str(APP_ROOT / "scripts" / "bootstrap_timescale.py")],
        cwd=APP_ROOT,
        check=True,
    )

    app_environment = os.environ.copy()
    app_environment.pop("TRION_ADMIN_DATABASE_URL", None)
    app_environment.pop("TRION_DOCKER_APP_PASSWORD", None)

    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8001",
            "--proxy-headers",
            "--forwarded-allow-ips=127.0.0.1",
        ],
        cwd=APP_ROOT,
        env=app_environment,
    )
    gateway_arguments = [
        str(GATEWAY),
        "-listen",
        os.environ.get("TRION_GATEWAY_LISTEN", "0.0.0.0:8000"),
        "-upstream",
        os.environ.get("TRION_GATEWAY_UPSTREAM", "http://127.0.0.1:8001"),
    ]
    allowed_hosts = os.environ.get("TRION_GATEWAY_ALLOWED_HOSTS", "").strip()
    if allowed_hosts:
        gateway_arguments.extend(["-allowed-hosts", allowed_hosts])

    # The gateway only needs listen/upstream/host configuration; never hand
    # it database, SMTP, or payment secrets.
    secret_markers = ("PASSWORD", "SECRET", "DATABASE_URL", "SMTP", "PAYSTACK")
    gateway_environment = {
        key: value
        for key, value in app_environment.items()
        if not any(marker in key for marker in secret_markers)
    }

    gateway: subprocess.Popen[bytes] | None = None
    result = 1
    try:
        gateway = subprocess.Popen(gateway_arguments, cwd=APP_ROOT, env=gateway_environment)
        while not SHUTDOWN.wait(0.25):
            if api.poll() is not None:
                print(f"FastAPI exited unexpectedly with status {api.returncode}.", file=sys.stderr, flush=True)
                result = api.returncode or 1
                break
            if gateway.poll() is not None:
                print(f"The Go gateway exited unexpectedly with status {gateway.returncode}.", file=sys.stderr, flush=True)
                result = gateway.returncode or 1
                break
        else:
            result = 0
    finally:
        if gateway is not None:
            stop_process(gateway)
        stop_process(api)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
