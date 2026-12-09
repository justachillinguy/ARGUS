"""Termux/local environment configuration inspection and safe migration helper.

Detects legacy local Termux `.env` files that fail strict production validation
(e.g. `ENVIRONMENT=production` with loopback CORS, SQLite DB, and missing/wildcard
`TRUSTED_HOSTS`) and migrates them safely with a timestamped backup while
preserving `SECRET_KEY`, database URLs, provider credentials, and user data.

Genuine remote or custom production deployments (non-loopback hosts, HTTPS origins,
or PostgreSQL databases) are never silently downgraded.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import secrets
import sys
from typing import Any
from urllib.parse import urlsplit

ENV_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
TERMUX_PREFIX_PATH = Path("/data/data/com.termux/files/usr")


def is_termux_environment() -> bool:
    """Detect whether ARGUS is running inside Android Termux."""
    if os.environ.get("TERMUX_VERSION"):
        return True
    prefix = os.environ.get("PREFIX", "")
    if prefix.startswith("/data/data/com.termux"):
        return True
    return TERMUX_PREFIX_PATH.is_dir()


def _strip_env_quotes(raw_value: str) -> str:
    value = raw_value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def parse_env_file(env_path: Path) -> tuple[list[str], dict[str, str]]:
    """Parse `.env` lines and return `(lines, key_values)` preserving order."""
    if not env_path.is_file():
        return [], {}
    lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    values: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = ENV_LINE_RE.match(line)
        if match:
            values[match.group(1).upper()] = _strip_env_quotes(match.group(2))
    return lines, values


def _split_csv(raw: str | None) -> list[str]:
    return [item.strip() for item in (raw or "").split(",") if item.strip()]


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlsplit(origin.strip())
    except ValueError:
        return False
    return parsed.scheme == "http" and (parsed.hostname or "").lower() in LOOPBACK_HOSTS


def _is_loopback_redirect(uri: str) -> bool:
    if not uri.strip():
        return True
    try:
        parsed = urlsplit(uri.strip())
    except ValueError:
        return False
    return parsed.scheme == "http" and (parsed.hostname or "").lower() in LOOPBACK_HOSTS


def inspect_env_config(env_path: Path, *, termux: bool | None = None) -> dict[str, Any]:
    """Inspect an `.env` file and classify local/Termux compatibility and safety."""
    running_termux = is_termux_environment() if termux is None else termux
    if not env_path.exists():
        return {
            "exists": False,
            "path": str(env_path),
            "is_termux": running_termux,
            "environment": "development",
            "trusted_hosts": [],
            "cors_origins": [],
            "database_url": "sqlite:///./data/argus.db",
            "is_local_termux_legacy": False,
            "is_remote_production": False,
            "needs_migration": True,
            "can_auto_migrate": True,
            "issues": ["Backend .env file does not exist yet."],
        }

    _, values = parse_env_file(env_path)
    environment = values.get("ENVIRONMENT", "development").strip().lower() or "development"
    trusted_hosts = _split_csv(values.get("TRUSTED_HOSTS", ""))
    cors_origins = _split_csv(values.get("CORS_ORIGINS", ""))
    database_url = values.get("DATABASE_URL", "sqlite:///./data/argus.db").strip() or "sqlite:///./data/argus.db"
    oauth_redirect = values.get("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
    secret_key = values.get("SECRET_KEY", "").strip()
    bootstrap_admin = values.get("ARGUS_BOOTSTRAP_DEFAULT_ADMIN", "false").strip().lower() in {"1", "true", "yes"}
    access_minutes_raw = values.get("ACCESS_TOKEN_MINUTES", "").strip()

    is_sqlite = database_url.lower().startswith("sqlite:")
    all_cors_loopback = all(_is_loopback_origin(origin) for origin in cors_origins)
    all_hosts_loopback_or_wildcard = all(host.lower() in LOOPBACK_HOSTS or host == "*" for host in trusted_hosts)
    redirect_loopback = _is_loopback_redirect(oauth_redirect)

    is_local_termux_legacy = (
        environment == "production"
        and is_sqlite
        and all_cors_loopback
        and all_hosts_loopback_or_wildcard
        and redirect_loopback
    )
    is_remote_production = environment == "production" and not is_local_termux_legacy

    issues: list[str] = []
    if environment == "production":
        if not trusted_hosts or "*" in trusted_hosts:
            issues.append("ENVIRONMENT=production without an explicit non-wildcard TRUSTED_HOSTS allowlist.")
        if "*" in cors_origins or any(not origin.startswith("https://") for origin in cors_origins):
            issues.append("ENVIRONMENT=production requires explicit HTTPS CORS_ORIGINS (no http:// or *).")
        if len(secret_key) < 32 or secret_key.lower() == "change-this-before-production":
            issues.append("ENVIRONMENT=production requires a unique SECRET_KEY of at least 32 characters.")
        if bootstrap_admin:
            issues.append("ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true is forbidden when ENVIRONMENT=production.")
        if access_minutes_raw:
            try:
                mins = int(access_minutes_raw)
                if mins < 5 or mins > 120:
                    issues.append("ACCESS_TOKEN_MINUTES must be between 5 and 120 in production.")
            except ValueError:
                issues.append("ACCESS_TOKEN_MINUTES must be an integer.")
    else:
        if not trusted_hosts or "*" in trusted_hosts:
            issues.append("TRUSTED_HOSTS is unset or wildcard (*); explicit 127.0.0.1,localhost is recommended.")
        if not cors_origins and running_termux:
            issues.append("CORS_ORIGINS is empty; loopback origins http://127.0.0.1:8000,http://localhost:8000 recommended.")

    needs_migration = bool(
        (running_termux and is_local_termux_legacy)
        or (environment != "production" and (not trusted_hosts or "*" in trusted_hosts))
    )
    can_auto_migrate = not is_remote_production and (is_local_termux_legacy or environment != "production")

    return {
        "exists": True,
        "path": str(env_path),
        "is_termux": running_termux,
        "environment": environment,
        "trusted_hosts": trusted_hosts,
        "cors_origins": cors_origins,
        "database_url": database_url,
        "is_local_termux_legacy": is_local_termux_legacy,
        "is_remote_production": is_remote_production,
        "needs_migration": needs_migration,
        "can_auto_migrate": can_auto_migrate,
        "issues": issues,
    }


def _upsert_env_lines(lines: list[str], updates: dict[str, str]) -> list[str]:
    remaining = dict(updates)
    new_lines: list[str] = []
    for line in lines:
        match = ENV_LINE_RE.match(line)
        if match:
            key = match.group(1).upper()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)
    for key, value in remaining.items():
        new_lines.append(f"{key}={value}")
    return new_lines


def _create_backup(env_path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = env_path.with_name(f"{env_path.name}.bak.{stamp}")
    counter = 1
    while candidate.exists():
        candidate = env_path.with_name(f"{env_path.name}.bak.{stamp}.{counter}")
        counter += 1
    candidate.write_bytes(env_path.read_bytes())
    try:
        os.chmod(candidate, 0o600)
    except OSError:
        pass
    return candidate


def migrate_local_env(
    env_path: Path,
    *,
    termux: bool | None = None,
    force_local: bool = False,
) -> dict[str, Any]:
    """Safely create or migrate a local/Termux `.env` file with backup.

    Preserves `SECRET_KEY`, `DATABASE_URL`, provider API keys, and custom entries.
    Never modifies a genuine remote production `.env`.
    """
    running_termux = is_termux_environment() if termux is None else termux
    status = inspect_env_config(env_path, termux=running_termux)

    if not status["exists"]:
        env_path.parent.mkdir(parents=True, exist_ok=True)
        secret = secrets.token_hex(32)
        lines = [
            "ENVIRONMENT=development",
            f"ARGUS_BOOTSTRAP_DEFAULT_ADMIN={'true' if running_termux else 'false'}",
            f"SECRET_KEY={secret}",
            "DATABASE_URL=sqlite:///./data/argus.db",
            "TRUSTED_HOSTS=127.0.0.1,localhost",
            "CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000",
            "MAX_HTTP_RESPONSE_BYTES=2500000",
        ]
        env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            os.chmod(env_path, 0o600)
        except OSError:
            pass
        return {
            "migrated": True,
            "status": "created_fresh",
            "backup_path": None,
            "changes": ["Created local development .env with explicit loopback TRUSTED_HOSTS=127.0.0.1,localhost."],
        }

    if status["is_remote_production"]:
        return {
            "migrated": False,
            "status": "refused_remote_production",
            "backup_path": None,
            "changes": [],
            "issues": status["issues"],
            "reason": (
                "Existing .env appears to be a non-local production configuration "
                "(non-loopback hosts, HTTPS origins, or non-SQLite database). "
                "Refusing to silently downgrade ENVIRONMENT=production. "
                "Update TRUSTED_HOSTS, CORS_ORIGINS, and SECRET_KEY manually in backend/.env."
            ),
        }

    if not status["needs_migration"] and not (force_local and status["is_local_termux_legacy"]):
        return {
            "migrated": False,
            "status": "up_to_date",
            "backup_path": None,
            "changes": [],
            "issues": status["issues"],
        }

    if not running_termux and status["is_local_termux_legacy"] and not force_local:
        return {
            "migrated": False,
            "status": "manual_repair_required",
            "backup_path": None,
            "changes": [],
            "issues": status["issues"],
            "reason": "Run `argus repair` to migrate this local production .env to local development defaults.",
        }

    lines, values = parse_env_file(env_path)
    updates: dict[str, str] = {}
    changes: list[str] = []

    if status["is_local_termux_legacy"]:
        updates["ENVIRONMENT"] = "development"
        changes.append("ENVIRONMENT: production -> development (local loopback Termux instance)")

    trusted = _split_csv(values.get("TRUSTED_HOSTS", ""))
    if not trusted or "*" in trusted:
        updates["TRUSTED_HOSTS"] = "127.0.0.1,localhost"
        changes.append("TRUSTED_HOSTS: set to 127.0.0.1,localhost")

    cors = _split_csv(values.get("CORS_ORIGINS", ""))
    if not cors:
        updates["CORS_ORIGINS"] = "http://127.0.0.1:8000,http://localhost:8000"
        changes.append("CORS_ORIGINS: set to http://127.0.0.1:8000,http://localhost:8000")

    if not values.get("SECRET_KEY", "").strip():
        updates["SECRET_KEY"] = secrets.token_hex(32)
        changes.append("SECRET_KEY: generated missing signing secret")

    if not updates:
        return {
            "migrated": False,
            "status": "up_to_date",
            "backup_path": None,
            "changes": [],
            "issues": status["issues"],
        }

    backup_path = _create_backup(env_path)
    updated_lines = _upsert_env_lines(lines, updates)
    env_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
    try:
        os.chmod(env_path, 0o600)
    except OSError:
        pass

    return {
        "migrated": True,
        "status": "migrated",
        "backup_path": str(backup_path),
        "changes": changes,
    }


def _main(argv: list[str] | None = None) -> int:
    import json

    parser = argparse.ArgumentParser(description="Inspect or safely migrate ARGUS local .env configuration.")
    parser.add_argument("--env-file", required=True, help="Path to backend/.env")
    parser.add_argument("--inspect", action="store_true", help="Inspect only without modifying")
    parser.add_argument("--migrate", action="store_true", help="Create or safely migrate local/Termux .env")
    parser.add_argument("--force-local", action="store_true", help="Allow migrating local legacy config outside Termux")
    ns = parser.parse_args(argv)

    env_path = Path(ns.env_file).expanduser()
    if ns.migrate:
        res = migrate_local_env(env_path, force_local=ns.force_local)
        print(json.dumps(res, indent=2))
        if res.get("status") == "refused_remote_production" and res.get("issues"):
            return 2
        return 0
    res = inspect_env_config(env_path)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
