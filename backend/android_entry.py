"""Embedded ARGUS backend, started by the Android Capacitor bridge."""
from __future__ import annotations

import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time

HEADER = b"x-argus-local-key"
ORIGIN = b"https://localhost"
BASE = "/api/v1"
_routes = {
    "GET": (
        r"/api/health",
        BASE + r"/(?:dashboard|modules|targets/detect|search|entities|collections|saved-searches)",
        BASE + r"/auth/(?:status|me|guest/summary)",
        BASE + r"/runtime/(?:capabilities|worker|collector-coverage|cases/\d+/job)",
        BASE + r"/intelligence/\d+(?:/(?:relationships|timeline|evidence))?",
        BASE + r"/media/[a-f0-9]{32}\.[a-z]+",
        BASE + r"/investigations(?:/export)?",
        BASE + r"/investigations/\d+(?:/(?:export|events|graph(?:/path)?|entities/\d+|evidence|resolutions|contradictions|hypotheses|timeline|annotations|intelligence|map|report\.(?:json|csv|html|md|pdf)))?",
        BASE + r"/collections/\d+/compare",
    ),
    "POST": (
        BASE + r"/auth/(?:guest|guest/convert|register|login|refresh|logout|change-password)",
        BASE + r"/runtime/(?:dns-lookup|(?:domain|url)-cases/\d+/run|cases/\d+/(?:review|routing|job(?:/cancel)?))",
        BASE + r"/investigations(?:/import|/upload-image|/\d+/(?:targets|hypotheses|annotations|summary|duplicate))?",
        BASE + r"/(?:collections|saved-searches|search/nl)",
        BASE + r"/intelligence/(?:ingest|analyze|decode|extract|correlate|\d+/reprocess)",
        BASE + r"/resolutions/\d+/decide",
    ),
    "PATCH": (BASE + r"/(?:investigations|contradictions|hypotheses)/\d+",),
    "DELETE": (BASE + r"/(?:auth/guest|investigations/\d+)",),
}
_ALLOWED = {method: tuple(re.compile(pattern) for pattern in patterns) for method, patterns in _routes.items()}


def local_only(app, key: str):
    """Authenticate every loopback API call before it enters the workspace app."""
    expected = key.encode("ascii")

    async def wrapped(scope, receive, send):
        if scope["type"] == "lifespan":
            return await app(scope, receive, send)
        if scope["type"] != "http":
            return
        headers = scope.get("headers", ())
        supplied = [value for name, value in headers if name == HEADER]
        method = scope.get("method")
        path = scope.get("path", "")
        preflight = method == "OPTIONS" and (b"origin", ORIGIN) in headers
        authorized = len(supplied) == 1 and hmac.compare_digest(supplied[0], expected)
        if preflight or (authorized and any(p.fullmatch(path) for p in _ALLOWED.get(method, ()))):
            return await app(scope, receive, send)
        status = 403 if not authorized else 404
        body = (b'{"detail":"Local workspace authorization required"}' if status == 403
                else b'{"detail":"This feature is unavailable in the Android local workspace"}')
        response_headers = [
            (b"content-type", b"application/json"), (b"cache-control", b"no-store"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        if (b"origin", ORIGIN) in headers:
            response_headers.extend([(b"access-control-allow-origin", ORIGIN), (b"vary", b"Origin")])
        await send({"type": "http.response.start", "status": status, "headers": response_headers})
        await send({"type": "http.response.body", "body": body})
    return wrapped


def _configure(data_dir: Path):
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    (data_dir / "uploads").mkdir(mode=0o700, exist_ok=True)
    secret_file = data_dir / "session.key"
    if not secret_file.exists():
        temp = data_dir / ".session.key.tmp"
        fd = os.open(temp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(secrets.token_hex(32))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, secret_file)
    secret = secret_file.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise RuntimeError("Invalid local signing key; existing workspace was left unchanged")
    os.environ.update({
        "ARGUS_DATA_DIR": str(data_dir),
        "ARGUS_IGNORE_DOTENV": "1",
        "ARGUS_EMBEDDED_ANDROID": "1",
        "DATABASE_URL": f"sqlite:///{data_dir / 'argus.db'}",
        "ENVIRONMENT": "production",
        "SECRET_KEY": secret,
        "TRUSTED_HOSTS": "127.0.0.1",
        "CORS_ORIGINS": ORIGIN.decode(),
        "ARGUS_BOOTSTRAP_DEFAULT_ADMIN": "false",
        "ALLOW_PUBLIC_REGISTRATION": "true",
        "GUEST_ENABLED": "true",
        "ENABLE_ACTIVE_PORT_CHECKS": "false",
    })


_lock = threading.Lock()
_thread = None
_server = None
_port = None
_key = None
_error = None
_data_path = None


def _acquire_workspace_lock(path: Path):
    # Android and the Linux test runner both support advisory flock. A crash
    # releases it automatically; never remove a live process's lock file.
    import fcntl

    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = (path / ".engine.lock").open("a+b")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        raise RuntimeError("The Android workspace is already open in another process") from None
    except BaseException:
        file.close()
        raise
    return file


def start(data_dir: str) -> str:
    """Idempotent per process. Return a port and in-memory capability after readiness."""
    global _thread, _server, _port, _key, _error, _data_path
    path = Path(data_dir).resolve()
    with _lock:
        if _data_path is not None and _data_path != path:
            raise RuntimeError("Cannot switch the Android workspace storage directory in a running process")
        if _thread is None or not _thread.is_alive():
            ownership = _acquire_workspace_lock(path)
            sock = None
            try:
                _configure(path)
                import uvicorn
                from app.main import app

                _data_path = path
                _key = secrets.token_hex(32)
                _error = None
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(("127.0.0.1", 0))
                sock.listen(128)
                _port = sock.getsockname()[1]
                _server = uvicorn.Server(uvicorn.Config(
                    local_only(app, _key), host="127.0.0.1", port=_port,
                    loop="asyncio", http="h11", lifespan="on", access_log=False,
                    proxy_headers=False, ws="none", log_config=None, timeout_graceful_shutdown=5,
                ))

                def run(server, bound_socket, exclusive_lock):
                    global _error
                    try:
                        server.run(sockets=[bound_socket])
                    except BaseException as exc:
                        _error = type(exc).__name__
                    finally:
                        bound_socket.close()
                        exclusive_lock.close()

                _thread = threading.Thread(target=run, args=(_server, sock, ownership),
                                           name="argus-local-http", daemon=True)
                _thread.start()
            except BaseException:
                if sock is not None:
                    sock.close()
                ownership.close()
                raise
        deadline = time.monotonic() + 30
        while _thread.is_alive() and not _server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        if not _thread.is_alive() or not _server.started:
            if _thread.is_alive():
                _server.should_exit = True
            raise RuntimeError("Local backend startup failed" + (f" ({_error})" if _error else " or timed out"))
        return json.dumps({"baseUrl": f"http://127.0.0.1:{_port}", "port": _port, "status": "ready", "accessKey": _key})


def stop() -> None:
    """Stop the listener (used by the host smoke test)."""
    with _lock:
        if _thread and _thread.is_alive():
            _server.should_exit = True
            _thread.join(timeout=25)
            if _thread.is_alive():
                raise RuntimeError("Local backend did not stop in time")
