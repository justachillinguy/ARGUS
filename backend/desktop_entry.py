"""Private loopback entry point for the desktop installer."""
from __future__ import annotations

from contextlib import contextmanager
import hmac
import os
from pathlib import Path
import re
import socket
import sys

import uvicorn

# Ensure backend package imports resolve cleanly when frozen by PyInstaller.
if getattr(sys, "frozen", False):
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass and meipass not in sys.path:
        sys.path.insert(0, meipass)

_ORIGINS = frozenset({
    b"http://tauri.localhost", b"https://tauri.localhost", b"tauri://localhost",
    b"http://localhost:5173", b"http://127.0.0.1:5173",
})
_READY = "/api/v1/internal/desktop-ready"
_STOP = "/api/v1/internal/shutdown"
_SECRET_PATTERN = re.compile(r"[a-f0-9]{64}")


def _has_key(headers, name: bytes, expected: bytes) -> bool:
    values = [value for key, value in headers if key == name]
    return len(values) == 1 and hmac.compare_digest(values[0], expected)


def desktop_only(app, access_key: str, handshake: str):
    """Distinguish app API requests from the shell's process-control requests."""
    expected = access_key.encode("ascii")
    control = handshake.encode("ascii")

    async def wrapped(scope, receive, send):
        if scope["type"] == "lifespan":
            return await app(scope, receive, send)
        if scope["type"] != "http":
            return
        headers = scope.get("headers", ())
        origins = [value for key, value in headers if key == b"origin"]
        origin = origins[0] if len(origins) == 1 and origins[0] in _ORIGINS else None
        client = scope.get("client")
        path = scope.get("path", "")
        method = scope.get("method")
        status = 403

        if client and client[0] == "127.0.0.1" and (not origins or origin):
            if path in {_READY, _STOP}:
                if not origins and _has_key(headers, b"x-argus-handshake", control):
                    if path == _READY and method == "GET":
                        status = 204
                    if path == _STOP and method == "POST":
                        return await app(scope, receive, send)
            elif path == "/api/v1/google/oauth/callback" and method == "GET" and not origins:
                # A top-level system-browser redirect cannot send the WebView
                # key. This existing endpoint authorizes its own short-lived,
                # single-use owner-bound OAuth state and PKCE exchange.
                return await app(scope, receive, send)
            elif path.startswith("/api/"):
                if method == "OPTIONS" and origin:
                    return await app(scope, receive, send)
                if _has_key(headers, b"x-argus-local-key", expected):
                    return await app(scope, receive, send)

        response_headers = [(b"cache-control", b"no-store")]
        body = b"" if status == 204 else b'{"detail":"Desktop workspace authorization required"}'
        if status != 204:
            response_headers.extend([
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ])
        if origin:
            response_headers.extend([(b"access-control-allow-origin", origin), (b"vary", b"Origin")])
        await send({"type": "http.response.start", "status": status, "headers": response_headers})
        await send({"type": "http.response.body", "body": body})
    return wrapped


@contextmanager
def _workspace_lock(data_path: Path):
    # Hold the OS lock until shutdown. The file remains, but a crash releases
    # the lock automatically. Never delete or recreate it while another process
    # could hold an open handle.
    with (data_path / ".desktop-engine.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            try:
                # Windows allows locking a range beyond EOF.
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("The desktop workspace is already open") from exc
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("The desktop workspace is already open") from exc
        yield


def _write_port(path: Path, port: int):
    pending = path.with_suffix(".tmp")
    try:
        # Keep process keys out of files and command-line arguments.
        with pending.open("x", encoding="ascii") as output:
            output.write(str(port))
            output.flush()
            os.fsync(output.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def main() -> int:
    data_dir = os.environ.get("ARGUS_DATA_DIR", "").strip()
    readiness_file = os.environ.get("ARGUS_DESKTOP_READY_FILE", "").strip()
    access_key = os.environ.get("ARGUS_DESKTOP_ACCESS_KEY", "")
    handshake = os.environ.get("ARGUS_LOCAL_HANDSHAKE", "")
    if not data_dir or not readiness_file or not all(
        _SECRET_PATTERN.fullmatch(value) for value in (access_key, handshake)
    ) or access_key == handshake:
        raise RuntimeError("Start this bundled backend through the ARGUS desktop application")

    data_path = Path(data_dir).resolve()
    data_path.mkdir(parents=True, exist_ok=True)
    (data_path / "uploads").mkdir(exist_ok=True)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{(data_path / 'argus.db').as_posix()}")
    os.environ["ARGUS_IGNORE_DOTENV"] = "1"

    with _workspace_lock(data_path):
        from app.main import app

        # No probe-and-release race: this same bound socket serves requests.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            if os.name == "nt":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind(("127.0.0.1", 0))
            listener.listen(128)
            port = listener.getsockname()[1]
            _write_port(Path(readiness_file), port)
            config = uvicorn.Config(
                desktop_only(app, access_key, handshake),
                host="127.0.0.1", port=port, log_level="info", access_log=False,
                loop="asyncio", http="h11", lifespan="on", proxy_headers=False, ws="none",
            )
            server = uvicorn.Server(config)
            app.state.uvicorn_server = server
            server.run(sockets=[listener])
            return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())
