"""PyInstaller entrypoint for the bundled ARGUS local Windows backend."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import sys

import uvicorn

# Ensure backend package imports resolve cleanly when frozen by PyInstaller
if getattr(sys, "frozen", False):
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass and meipass not in sys.path:
        sys.path.insert(0, meipass)

# Configure ARGUS_DATA_DIR / DATABASE_URL before importing app.main/settings
_early_data_dir = os.environ.get("ARGUS_DATA_DIR", "").strip()
if _early_data_dir:
    _data_path = Path(_early_data_dir)
    _data_path.mkdir(parents=True, exist_ok=True)
    (_data_path / "uploads").mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{(_data_path / 'argus.db').as_posix()}")

from app.main import app  # noqa: E402


def main() -> int:
    data_dir = os.environ.get("ARGUS_DATA_DIR", "").strip()
    if data_dir:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        (Path(data_dir) / "uploads").mkdir(parents=True, exist_ok=True)

    log_file = os.environ.get("ARGUS_LOG_FILE", "").strip()
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(log_path),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )

    host = os.environ.get("ARGUS_HOST", "127.0.0.1").strip() or "127.0.0.1"
    if host not in {"127.0.0.1", "localhost", "::1"}:
        # Local desktop mode must never expose itself to a public network interface.
        host = "127.0.0.1"
    port = int(os.environ.get("ARGUS_PORT", "8000"))

    config = uvicorn.Config(app, host=host, port=port, log_level="info", access_log=False)
    server = uvicorn.Server(config)
    app.state.uvicorn_server = server
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
