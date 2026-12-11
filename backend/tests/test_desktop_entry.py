"""Smoke-test the desktop backend entry point or its installed frozen executable."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import httpx
import pytest


def test_desktop_loopback_guard_and_restart_preserve_workspace(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    frozen = os.environ.get("ARGUS_TEST_DESKTOP_EXE")
    if frozen:
        executable = Path(frozen).resolve(strict=True)
        assert executable.is_file()
        command = [str(executable)]
    else:
        command = [sys.executable, "-m", "desktop_entry"]
    data_dir = tmp_path / "workspace"
    shared = {
        **os.environ,
        "ARGUS_DATA_DIR": str(data_dir),
        "ARGUS_BOOTSTRAP_DEFAULT_ADMIN": "false",
        "ENVIRONMENT": "development",
        "SECRET_KEY": secrets.token_hex(32),
        "DATABASE_URL": f"sqlite:///{(data_dir / 'argus.db').as_posix()}",
        "TRUSTED_HOSTS": "127.0.0.1",
        "CORS_ORIGINS": "https://tauri.localhost",
        "GUEST_ENABLED": "true",
        "ENABLE_ACTIVE_PORT_CHECKS": "false",
    }

    def start(name):
        ready_file = tmp_path / f"{name}.port"
        app_key, control_key = secrets.token_hex(32), secrets.token_hex(32)
        log_path = tmp_path / f"{name}.log"
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                command,
                cwd=tmp_path if frozen else backend,
                env={
                    **shared,
                    "ARGUS_DESKTOP_READY_FILE": str(ready_file),
                    "ARGUS_DESKTOP_ACCESS_KEY": app_key,
                    "ARGUS_LOCAL_HANDSHAKE": control_key,
                },
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        return process, ready_file, app_key, control_key, log_path

    @contextmanager
    def engine(name):
        process, ready_file, app_key, control_key, log = start(name)
        try:
            with httpx.Client(timeout=1, trust_env=False) as http:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline and process.poll() is None:
                    if ready_file.is_file():
                        origin = f"http://127.0.0.1:{ready_file.read_text()}"
                        try:
                            if http.get(
                                f"{origin}/api/v1/internal/desktop-ready",
                                headers={"X-ARGUS-Handshake": control_key},
                            ).status_code == 204:
                                break
                        except httpx.RequestError:
                            pass
                    time.sleep(0.05)
                else:
                    pytest.fail(f"Desktop test backend failed to start: {log.read_text()[-2000:]}")
                yield http, origin, {"X-Argus-Local-Key": app_key}, {"X-ARGUS-Handshake": control_key}
                assert http.post(f"{origin}/api/v1/internal/shutdown", headers={
                    "X-ARGUS-Handshake": control_key,
                }).status_code == 200
                assert process.wait(timeout=10) == 0
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    with engine("first") as (http, origin, access, control):
        health = f"{origin}/api/health"
        assert http.get(health).status_code == 403
        assert http.get(health, headers=control).status_code == 403
        assert http.get(health, headers=access).json()["status"] == "ok"
        duplicate_headers = [*access.items(), *access.items()]
        assert http.get(health, headers=duplicate_headers).status_code == 403
        assert http.get(f"{origin}/api/v1/google/oauth/callback?state=synthetic_invalid_state").status_code == 400
        assert http.get(health, headers={**access, "Origin": "https://untrusted.invalid"}).status_code == 403
        assert http.get(f"{origin}/api/v1/internal/desktop-ready", headers=access).status_code == 403
        assert http.post(f"{origin}/api/v1/internal/shutdown", headers=access).status_code == 403
        assert http.options(f"{origin}/api/health", headers={
            "Origin": "https://tauri.localhost",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Argus-Local-Key",
        }).status_code == 200
        duplicate, duplicate_ready, _, _, duplicate_log = start("duplicate")
        try:
            assert duplicate.wait(timeout=10) != 0
            assert not duplicate_ready.exists()
            assert "workspace is already open" in duplicate_log.read_text()
        finally:
            if duplicate.poll() is None:
                duplicate.kill()
                duplicate.wait(timeout=5)

        guest = http.post(f"{origin}/api/v1/auth/guest", json={"client_type": "windows"}, headers=access)
        assert guest.status_code == 200
        auth = {"Authorization": f"Bearer {guest.json()['access_token']}"}
        refresh_token = guest.json()["refresh_token"]
        first_key = access
        response = http.post(f"{origin}/api/v1/investigations", headers={**access, **auth}, json={
            "title": "Synthetic desktop fixture",
            "target_type": "domain",
            "target": "example.com",
            "mode": "manual",
        })
        assert response.status_code == 201
        investigation_id = response.json()["id"]

    with engine("replacement") as (http, origin, access, _):
        assert http.get(f"{origin}/api/health", headers=first_key).status_code == 403
        refresh = http.post(f"{origin}/api/v1/auth/refresh", headers=access, json={
            "client_type": "windows", "refresh_token": refresh_token,
        })
        assert refresh.status_code == 200
        auth = {"Authorization": f"Bearer {refresh.json()['access_token']}"}
        response = http.get(f"{origin}/api/v1/investigations/{investigation_id}", headers={**access, **auth})
        assert response.status_code == 200
        assert response.json()["investigation"]["title"] == "Synthetic desktop fixture"
