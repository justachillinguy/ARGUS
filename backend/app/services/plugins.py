"""Versioned isolated plugin manifest validator and sandboxed subprocess runner."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from sqlalchemy.orm import Session

from app.models import PluginManifest


PLUGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,80}$")
ALLOWED_PERMISSION_RE = re.compile(r"^(?:network:[a-z0-9.-]+:(?:80|443)|evidence:write|entity:write:[a-z0-9_]+|secrets:read:[A-Z0-9_]+)$")
PLUGINS_DIR = (
    Path(os.environ["ARGUS_DATA_DIR"]) / "plugins"
    if os.environ.get("ARGUS_DATA_DIR")
    else Path(__file__).resolve().parents[2] / "plugins"
)


def validate_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        raise ValueError("Plugin manifest must be a JSON object.")
    schema_version = str(manifest.get("schema_version") or "")
    if schema_version != "1.0":
        raise ValueError("Unsupported plugin schema_version (expected '1.0').")
    plugin_id = str(manifest.get("id") or "")
    if not PLUGIN_ID_RE.fullmatch(plugin_id):
        raise ValueError("Plugin id must be lowercase alphanumeric/dot/dash/underscore (3-80 chars).")
    name = str(manifest.get("name") or "").strip()
    if len(name) < 2:
        raise ValueError("Plugin name is required.")
    supported = manifest.get("supported_entities") or []
    if not isinstance(supported, list) or not supported:
        raise ValueError("Plugin supported_entities must be a non-empty list.")
    permissions = manifest.get("permissions") or []
    if not isinstance(permissions, list):
        raise ValueError("Plugin permissions must be a list.")
    for perm in permissions:
        if not isinstance(perm, str) or not ALLOWED_PERMISSION_RE.fullmatch(perm):
            raise ValueError(f"Disallowed or invalid plugin permission '{perm}'.")
    execution = manifest.get("execution") or {}
    if execution.get("mode") not in {None, "isolated-worker"}:
        raise ValueError("Third-party plugins must run in 'isolated-worker' mode.")
    return manifest


def register_plugin(db: Session, manifest: dict[str, Any], entrypoint: str = "", enabled: bool = True) -> PluginManifest:
    validated = validate_manifest(manifest)
    plugin_id = validated["id"]
    row = db.query(PluginManifest).filter_by(plugin_id=plugin_id).first()
    if not row:
        row = PluginManifest(
            plugin_id=plugin_id,
            schema_version=validated["schema_version"],
            name=validated["name"],
            version=str(validated.get("version") or "1.0.0"),
            author=str(validated.get("author") or ""),
            description=str(validated.get("description") or ""),
            manifest_json=json.dumps(validated, ensure_ascii=False),
            entrypoint=entrypoint,
            permissions_json=json.dumps(validated.get("permissions") or []),
            enabled=enabled,
        )
        db.add(row)
    else:
        row.name = validated["name"]
        row.version = str(validated.get("version") or "1.0.0")
        row.author = str(validated.get("author") or "")
        row.description = str(validated.get("description") or "")
        row.manifest_json = json.dumps(validated, ensure_ascii=False)
        row.entrypoint = entrypoint
        row.permissions_json = json.dumps(validated.get("permissions") or [])
        row.enabled = enabled
    db.commit()
    db.refresh(row)
    return row


def execute_isolated_plugin(plugin: PluginManifest, target_type: str, target_value: str) -> dict[str, Any]:
    """Run a registered plugin inside an isolated subprocess with minimal env and strict timeout."""
    if not plugin.enabled:
        raise RuntimeError(f"Plugin '{plugin.plugin_id}' is disabled.")
    if not plugin.entrypoint:
        raise RuntimeError(f"Plugin '{plugin.plugin_id}' is manifest-only (no isolated worker entrypoint configured).")

    PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
    ep_path = (PLUGINS_DIR / plugin.entrypoint).resolve()
    if not str(ep_path).startswith(str(PLUGINS_DIR.resolve())) or not ep_path.is_file():
        raise RuntimeError("Plugin entrypoint must resolve inside backend/plugins/.")

    manifest = json.loads(plugin.manifest_json or "{}")
    execution = manifest.get("execution") or {}
    timeout_s = max(2, min(30, int(execution.get("timeout_seconds", 15))))
    permissions = json.loads(plugin.permissions_json or "[]")

    # Isolated environment: pass ONLY explicitly permitted secrets
    isolated_env = {"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1", "ARGUS_PLUGIN_SANDBOX": "1"}
    for perm in permissions:
        if isinstance(perm, str) and perm.startswith("secrets:read:"):
            secret_name = perm.split("secrets:read:", 1)[1]
            if secret_name in os.environ:
                isolated_env[secret_name] = os.environ[secret_name]

    request_payload = json.dumps({"plugin_id": plugin.plugin_id, "target_type": target_type, "target": target_value})
    proc = subprocess.run(
        [sys.executable, "-I", str(ep_path)],
        input=request_payload.encode("utf-8"),
        capture_output=True,
        timeout=timeout_s,
        env=isolated_env,
        cwd=str(PLUGINS_DIR),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Plugin exited {proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')[:300]}")
    if len(proc.stdout) > 512_000:
        raise RuntimeError("Plugin stdout exceeded 512KB limit.")
    data = json.loads(proc.stdout.decode("utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError("Plugin output must be a JSON object.")
    return data
