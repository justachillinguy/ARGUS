"""Regression tests for Termux startup reliability, .env migration, and native cryptography."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from cryptography.fernet import Fernet
from pydantic import ValidationError
import pytest

from app.core.config import Settings, format_configuration_error
from app.core.env_migration import inspect_env_config, migrate_local_env


def test_legacy_termux_env_migrates_safely_with_backup_and_preserves_secrets(tmp_path: Path):
    env_file = tmp_path / ".env"
    original_text = (
        "# Legacy Termux config\n"
        "ENVIRONMENT=production\n"
        "SECRET_KEY=super-secret-existing-key-1234567890abcdef\n"
        "DATABASE_URL=sqlite:///./data/argus.db\n"
        "CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000\n"
        "HIBP_API_KEY=hibp-secret-value\n"
        "MAX_HTTP_RESPONSE_BYTES=1000000\n"
    )
    env_file.write_text(original_text, encoding="utf-8")

    status = inspect_env_config(env_file, termux=True)
    assert status["is_local_termux_legacy"] is True
    assert status["is_remote_production"] is False
    assert status["needs_migration"] is True

    result = migrate_local_env(env_file, termux=True)
    assert result["migrated"] is True
    assert result["status"] == "migrated"
    backup = Path(result["backup_path"])
    assert backup.is_file()
    assert backup.read_text(encoding="utf-8") == original_text

    migrated_text = env_file.read_text(encoding="utf-8")
    assert "ENVIRONMENT=development" in migrated_text
    assert "TRUSTED_HOSTS=127.0.0.1,localhost" in migrated_text
    assert "SECRET_KEY=super-secret-existing-key-1234567890abcdef" in migrated_text
    assert "HIBP_API_KEY=hibp-secret-value" in migrated_text
    assert "DATABASE_URL=sqlite:///./data/argus.db" in migrated_text

    # Re-running migration is idempotent and creates no extra backups
    second = migrate_local_env(env_file, termux=True)
    assert second["migrated"] is False
    assert second["status"] == "up_to_date"

    # Settings loads cleanly from the migrated .env
    cfg = Settings(_env_file=str(env_file))
    assert cfg.environment == "development"
    assert cfg.trusted_host_list == ["127.0.0.1", "localhost"]


def test_fresh_termux_env_creation(tmp_path: Path):
    env_file = tmp_path / "backend" / ".env"
    res = migrate_local_env(env_file, termux=True)
    assert res["migrated"] is True
    assert res["status"] == "created_fresh"
    cfg = Settings(_env_file=str(env_file))
    assert cfg.environment == "development"
    assert cfg.trusted_host_list == ["127.0.0.1", "localhost"]
    assert cfg.cors_list == ["http://127.0.0.1:8000", "http://localhost:8000"]
    assert cfg.argus_bootstrap_default_admin is True
    assert len(cfg.secret_key) >= 32


def test_remote_production_env_is_never_silently_downgraded(tmp_path: Path):
    env_file = tmp_path / ".env"
    prod_text = (
        "ENVIRONMENT=production\n"
        "SECRET_KEY=production-secret-key-with-plenty-of-randomness-1234\n"
        "DATABASE_URL=postgresql+psycopg://argus:pw@db.internal:5432/argus\n"
        "CORS_ORIGINS=https://argus.example.org\n"
    )
    env_file.write_text(prod_text, encoding="utf-8")

    status = inspect_env_config(env_file, termux=True)
    assert status["is_remote_production"] is True
    assert status["is_local_termux_legacy"] is False

    res = migrate_local_env(env_file, termux=True, force_local=True)
    assert res["migrated"] is False
    assert res["status"] == "refused_remote_production"
    assert env_file.read_text(encoding="utf-8") == prod_text


def test_configuration_error_message_is_readable_and_actionable(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ENVIRONMENT=production\n"
        "SECRET_KEY=short\n"
        "DATABASE_URL=sqlite:///./data/argus.db\n"
        "CORS_ORIGINS=http://127.0.0.1:8000\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=str(env_file))

    msg = format_configuration_error(exc_info.value, env_path=env_file, termux=True)
    assert "Configuration error" in msg
    assert "argus repair" in msg
    assert "Traceback" not in msg


def test_cryptography_fernet_roundtrip_and_version():
    import cryptography

    major = int(cryptography.__version__.split(".")[0])
    assert 50 <= major < 52
    key = Fernet.generate_key()
    token = Fernet(key).encrypt(b"argus-termux-verified")
    assert Fernet(key).decrypt(token) == b"argus-termux-verified"


def test_requirements_txt_accepts_native_termux_cryptography_51():
    req = Path(__file__).resolve().parents[1] / "requirements.txt"
    content = req.read_text(encoding="utf-8")
    assert "cryptography>=50.0.0,<52.0" in content


def test_argus_cli_doctor_and_repair_preserve_database(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2]
    cli = repo_root / "argus_cli.py"
    home = tmp_path / "argus_home"
    (home / "backend" / "data").mkdir(parents=True)
    (home / "frontend" / "dist").mkdir(parents=True)
    (home / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")

    # Copy minimal backend link/files or point PYTHONPATH to repo backend for doctor probe
    db_file = home / "backend" / "data" / "argus.db"
    db_file.write_bytes(b"SQLite-placeholder-preserve-me")
    env_file = home / "backend" / ".env"
    env_file.write_text(
        "ENVIRONMENT=production\n"
        "SECRET_KEY=keep-this-exact-secret-key-0123456789abcdef\n"
        "DATABASE_URL=sqlite:///./data/argus.db\n"
        "CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000\n",
        encoding="utf-8",
    )

    # Create symlink to repo backend/app so doctor runs against isolated home
    (home / "backend" / "app").symlink_to(repo_root / "backend" / "app")
    venv_bin = home / "backend" / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    venv_bin.mkdir(parents=True)
    (venv_bin / ("python.exe" if os.name == "nt" else "python")).symlink_to(sys.executable)
    (home / "backend" / ".venv" / "pyvenv.cfg").write_text(
        f"home = {Path(sys.executable).parent}\ninclude-system-site-packages = true\n",
        encoding="utf-8",
    )

    env_vars = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP")}
    env_vars["ARGUS_HOME"] = str(home)
    env_vars["PATH"] = "/data/data/com.termux/files/usr/bin:/usr/bin:/bin"
    proc_rep = subprocess.run([sys.executable, str(cli), "repair"], capture_output=True, text=True, env=env_vars)
    assert proc_rep.returncode == 0, proc_rep.stderr
    assert db_file.read_bytes() == b"SQLite-placeholder-preserve-me"

    proc_doc = subprocess.run([sys.executable, str(cli), "doctor", "--json"], capture_output=True, text=True, env=env_vars)
    report = json.loads(proc_doc.stdout)
    checks_by_name = {c["check"]: c for c in report["checks"]}
    assert checks_by_name["Trusted hosts"]["status"] == "ok"
    assert checks_by_name["Cryptography"]["status"] == "ok"
    assert checks_by_name["Environment configuration"]["status"] == "ok"
