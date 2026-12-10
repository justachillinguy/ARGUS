#!/usr/bin/env python3
"""ARGUS local service controller (cross-platform: Linux, Termux, macOS, Windows)."""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_HOME = Path(__file__).resolve().parent
HOME = Path(os.environ.get("ARGUS_HOME", DEFAULT_HOME)).expanduser()
RUN = HOME / "run"
LOGS = HOME / "logs"
PID_FILE = RUN / "argus.pid"
LOG_FILE = LOGS / "argus.log"
BACKEND = HOME / "backend"
FRONTEND_DIST = HOME / "frontend" / "dist"
ENV_FILE = BACKEND / ".env"
IS_WINDOWS = os.name == "nt"
VENV_DIR = BACKEND / ".venv"
VENV_PY = VENV_DIR / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
UVICORN = VENV_DIR / ("Scripts/uvicorn.exe" if IS_WINDOWS else "bin/uvicorn")
HOST = os.environ.get("ARGUS_HOST", "127.0.0.1")
PORT = int(os.environ.get("ARGUS_PORT", "8000"))
BASE_URL = f"http://{HOST}:{PORT}"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.env_migration import (  # noqa: E402
    inspect_env_config,
    is_termux_environment,
    migrate_local_env,
    parse_env_file,
)


def pid_value() -> int | None:
    try:
        return int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None


def process_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if IS_WINDOWS:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def health() -> bool:
    try:
        with urllib.request.urlopen(BASE_URL + "/api/health", timeout=1.5) as response:
            return response.status == 200
    except Exception:
        return False


def _port_in_use(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.6)
        return sock.connect_ex((host, port)) == 0


def _venv_system_site_packages() -> bool | None:
    cfg = VENV_DIR / "pyvenv.cfg"
    if not cfg.is_file():
        return None
    for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().lower().startswith("include-system-site-packages"):
            return line.split("=", 1)[-1].strip().lower() == "true"
    return None


def _probe_venv_runtime() -> dict:
    if not VENV_PY.exists():
        return {"ok": False, "error": f"Virtual environment Python missing: {VENV_PY}"}
    probe_code = """
import importlib, json, sys

required = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("sqlalchemy", "SQLAlchemy"),
    ("pydantic_settings", "pydantic-settings"),
    ("requests", "requests"),
    ("dns", "dnspython"),
    ("multipart", "python-multipart"),
    ("PIL", "Pillow"),
    ("phonenumbers", "phonenumbers"),
]
missing = []
for mod, pkg in required:
    try:
        importlib.import_module(mod)
    except Exception as exc:
        missing.append(f"{pkg}: {exc}")

crypto_ok = False
crypto_ver = ""
crypto_path = ""
fernet_ok = False
crypto_err = ""
try:
    import cryptography
    from cryptography.fernet import Fernet
    crypto_ver = getattr(cryptography, "__version__", "")
    crypto_path = str(getattr(cryptography, "__file__", ""))
    major = int((crypto_ver.split(".")[0] or "0"))
    crypto_ok = 50 <= major < 52
    key = Fernet.generate_key()
    token = Fernet(key).encrypt(b"argus-doctor-check")
    fernet_ok = Fernet(key).decrypt(token) == b"argus-doctor-check"
    if not crypto_ok:
        crypto_err = f"Incompatible cryptography version {crypto_ver} (expected >=50.0.0,<52.0)"
except Exception as exc:
    crypto_err = str(exc)

settings_ok = False
settings_err = ""
app_ok = False
app_err = ""
db_ok = False
db_err = ""
try:
    from app.core.config import Settings
    Settings()
    settings_ok = True
    try:
        from app.core.database import engine
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        db_ok = True
    except Exception as exc:
        db_err = str(exc)
    try:
        import app.main  # noqa: F401
        app_ok = True
    except Exception as exc:
        app_err = str(exc)
except Exception as exc:
    settings_err = str(exc)

print(json.dumps({
    "python_version": sys.version.split()[0],
    "missing_dependencies": missing,
    "cryptography_ok": crypto_ok and fernet_ok,
    "cryptography_version": crypto_ver,
    "cryptography_path": crypto_path,
    "fernet_ok": fernet_ok,
    "cryptography_error": crypto_err,
    "settings_ok": settings_ok,
    "settings_error": settings_err,
    "db_ok": db_ok,
    "db_error": db_err,
    "app_ok": app_ok,
    "app_error": app_err,
}))
"""
    proc = subprocess.run(
        [str(VENV_PY), "-c", probe_code],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return {"ok": False, "error": detail[-1] if detail else f"Probe exited with {proc.returncode}"}
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        data["ok"] = True
        return data
    except Exception as exc:
        return {"ok": False, "error": f"Could not parse runtime probe: {exc}"}


def doctor(*, as_json: bool = False, auto_fix: bool = False) -> int:
    """Run comprehensive ARGUS environment, dependency, config, and readiness diagnostics."""
    termux = is_termux_environment()
    if auto_fix:
        repair(quiet=True)

    env_status = inspect_env_config(ENV_FILE, termux=termux)
    _, env_vals = parse_env_file(ENV_FILE) if ENV_FILE.is_file() else ([], {})
    venv_sys = _venv_system_site_packages()
    probe = _probe_venv_runtime()
    frontend_ready = (FRONTEND_DIST / "index.html").is_file()
    api_healthy = health()
    port_busy = _port_in_use(HOST, PORT)

    checks: list[dict[str, str]] = []

    def add(name: str, status: str, detail: str, fix: str = "") -> None:
        checks.append({"check": name, "status": status, "detail": detail, "fix": fix})

    # 1. Python version
    py_ver = probe.get("python_version") or sys.version.split()[0]
    major, minor = sys.version_info[:2]
    if (major, minor) >= (3, 11):
        add("Python version", "ok", f"Python {py_ver} ({'Termux' if termux else sys.platform})")
    else:
        add("Python version", "warn", f"Python {py_ver} (3.11+ recommended)", "Install Python 3.11+.")

    # 2. Virtual environment
    if not VENV_PY.exists():
        add("Virtual environment", "fail", f"Missing {VENV_PY}", "Run `bash install.sh` to build backend/.venv.")
    elif termux and venv_sys is False:
        add(
            "Virtual environment",
            "fail",
            "Termux .venv created without --system-site-packages (cannot access native python-cryptography).",
            "Run `bash install.sh` to safely rebuild .venv with --system-site-packages (preserves data & .env).",
        )
    else:
        add("Virtual environment", "ok", f"{VENV_DIR} (system-site-packages={venv_sys})")

    # 3. Required dependencies
    missing = probe.get("missing_dependencies") or []
    if not probe.get("ok"):
        add("Required dependencies", "fail", probe.get("error", "Runtime probe failed"), "Run `bash install.sh` or `argus repair`.")
    elif missing:
        add("Required dependencies", "fail", "; ".join(missing), "Run `bash install.sh` to reconcile backend/requirements.txt.")
    else:
        add("Required dependencies", "ok", "All required FastAPI/SQLAlchemy/OSINT packages import cleanly.")

    # 4. Cryptography availability
    if probe.get("cryptography_ok") and probe.get("fernet_ok"):
        add("Cryptography", "ok", f"cryptography {probe.get('cryptography_version')} + Fernet OK ({probe.get('cryptography_path')})")
    else:
        fix_cmd = "pkg install -y python-cryptography && bash install.sh" if termux else "Reinstall cryptography>=50.0.0,<52.0 inside backend/.venv."
        add("Cryptography", "fail", probe.get("cryptography_error") or "cryptography/Fernet unavailable", fix_cmd)

    # 5. Environment configuration
    if not env_status["exists"]:
        add("Environment configuration", "fail", f"Missing {ENV_FILE}", "Run `argus repair` or `bash install.sh` to create backend/.env.")
    elif env_status["is_local_termux_legacy"]:
        add(
            "Environment configuration",
            "fail",
            "Legacy Termux .env uses ENVIRONMENT=production with loopback settings.",
            "Run `argus repair` (backs up .env and migrates safely to ENVIRONMENT=development).",
        )
    elif env_status["issues"]:
        add("Environment configuration", "fail", " ".join(env_status["issues"]), f"Inspect and update {ENV_FILE} or run `argus repair`.")
    else:
        secret_len = len(env_vals.get("SECRET_KEY", ""))
        add("Environment configuration", "ok", f"ENVIRONMENT={env_status['environment']} (SECRET_KEY len={secret_len})")

    # 6. Trusted hosts
    hosts = env_status.get("trusted_hosts") or []
    if env_status.get("environment") == "production" and (not hosts or "*" in hosts):
        fix = "Run `argus repair`." if env_status.get("is_local_termux_legacy") else f"Set explicit TRUSTED_HOSTS in {ENV_FILE}."
        add("Trusted hosts", "fail", f"Production requires explicit TRUSTED_HOSTS (current: {hosts or 'unset'})", fix)
    elif not hosts or "*" in hosts:
        add("Trusted hosts", "warn", f"TRUSTED_HOSTS is {hosts or ['*']}; explicit 127.0.0.1,localhost recommended.", "Run `argus repair`.")
    else:
        add("Trusted hosts", "ok", ", ".join(hosts))

    # 7. Frontend build
    if frontend_ready:
        add("Frontend build", "ok", f"Built SPA present at {FRONTEND_DIST}")
    else:
        add("Frontend build", "warn", f"Missing {FRONTEND_DIST / 'index.html'}", "Run `(cd frontend && npm install && npm run build)` or `bash install.sh`.")

    # 8. Database accessibility
    if probe.get("db_ok"):
        add("Database accessibility", "ok", f"Accessible ({env_status.get('database_url')})")
    elif probe.get("settings_ok") is False:
        add("Database accessibility", "warn", "Skipped until Settings validation succeeds.", "Fix environment configuration first.")
    else:
        add("Database accessibility", "fail", probe.get("db_error") or "Database connection failed", f"Check permissions on {BACKEND / 'data'}.")

    # 9. Port conflicts
    if api_healthy:
        add("Port status", "ok", f"ARGUS is currently serving on {BASE_URL}")
    elif port_busy:
        add("Port status", "fail", f"Port {HOST}:{PORT} is occupied by another process", f"Stop the conflicting process or start with ARGUS_PORT=8001 argus start.")
    else:
        add("Port status", "ok", f"{HOST}:{PORT} is available")

    # 10. Backend startup readiness
    if probe.get("settings_ok") and probe.get("app_ok"):
        add("Backend startup readiness", "ok", "Settings validated and app.main imported cleanly.")
    else:
        err = probe.get("settings_error") or probe.get("app_error") or probe.get("error") or "Startup check failed"
        fix = "Run `argus repair`." if env_status.get("is_local_termux_legacy") else "Resolve configuration or dependency errors above."
        add("Backend startup readiness", "fail", err.splitlines()[0], fix)

    failed = any(item["status"] == "fail" for item in checks)
    if as_json:
        print(json.dumps({"ok": not failed, "termux": termux, "checks": checks}, indent=2))
        return 1 if failed else 0

    print(f"\nARGUS Doctor ({HOME})")
    print("=" * 48)
    for item in checks:
        tag = {"ok": "[OK]  ", "warn": "[WARN]", "fail": "[FAIL]"}[item["status"]]
        print(f"{tag} {item['check']}: {item['detail']}")
        if item["fix"]:
            print(f"       Fix: {item['fix']}")
    print("")
    return 1 if failed else 0


def repair(*, quiet: bool = False) -> int:
    """Safely repair local/Termux configuration with automatic .env backup."""
    termux = is_termux_environment()
    res = migrate_local_env(ENV_FILE, termux=termux, force_local=True)
    status = res.get("status")
    if status == "refused_remote_production":
        print(f"[ARGUS] Repair refused: {res.get('reason')}", file=sys.stderr)
        for issue in res.get("issues") or []:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    if not quiet:
        if res.get("migrated"):
            print(f"[ARGUS] Environment repaired ({status}):")
            if res.get("backup_path"):
                print(f"  Backup: {res['backup_path']}")
            for ch in res.get("changes") or []:
                print(f"  - {ch}")
        else:
            print(f"[ARGUS] Environment configuration status: {status}")

    if termux and _venv_system_site_packages() is False:
        print("[ARGUS] Note: backend/.venv lacks --system-site-packages. Run `bash install.sh` to enable native python-cryptography without deleting data.")
    return 0


def _preflight_before_start() -> bool:
    termux = is_termux_environment()
    env_status = inspect_env_config(ENV_FILE, termux=termux)

    if not env_status["exists"] or (termux and env_status["is_local_termux_legacy"]):
        res = migrate_local_env(ENV_FILE, termux=termux)
        if res.get("migrated"):
            print(f"[ARGUS] Applied safe local configuration migration ({res.get('status')}).")
            if res.get("backup_path"):
                print(f"[ARGUS] Backup saved to: {res['backup_path']}")
    elif env_status["issues"] and env_status["environment"] == "production":
        print("[ARGUS] Startup blocked: invalid production configuration in backend/.env:", file=sys.stderr)
        for issue in env_status["issues"]:
            print(f"  - {issue}", file=sys.stderr)
        if env_status["is_local_termux_legacy"]:
            print("Run `argus repair` to migrate safely to local development defaults.", file=sys.stderr)
        else:
            print("Run `argus doctor` for detailed diagnostics.", file=sys.stderr)
        return False

    crypto_check = subprocess.run(
        [
            str(VENV_PY),
            "-c",
            "from cryptography.fernet import Fernet; k = Fernet.generate_key(); assert Fernet(k).decrypt(Fernet(k).encrypt(b'ok')) == b'ok'",
        ],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if crypto_check.returncode != 0:
        print("[ARGUS] Cryptography check failed inside backend/.venv.", file=sys.stderr)
        if termux:
            print("Run: pkg install -y python-cryptography && bash install.sh", file=sys.stderr)
        else:
            print("Run `argus doctor` to inspect missing Python dependencies.", file=sys.stderr)
        return False
    return True


def start() -> int:
    if not VENV_PY.exists():
        print(f"ARGUS is not installed yet (missing {VENV_PY}). Run `bash install.sh` first.")
        return 2
    if health():
        print(f"ARGUS is already running: {BASE_URL}")
        return 0
    old_pid = pid_value()
    if process_alive(old_pid):
        print(f"A process with PID {old_pid} exists but the API is not responding. Check: {LOG_FILE}")
        return 1
    if not _preflight_before_start():
        return 1
    RUN.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    backend_data = BACKEND / "data"
    backend_data.mkdir(parents=True, exist_ok=True)
    child_env = os.environ.copy()
    if HOST not in {"127.0.0.1", "localhost", "::1"} and "TRUSTED_HOSTS" not in child_env:
        _, env_vals = parse_env_file(ENV_FILE) if ENV_FILE.is_file() else ([], {})
        if (env_vals.get("ENVIRONMENT", "development").strip().lower() or "development") != "production":
            child_env["TRUSTED_HOSTS"] = "*"

    log_handle = open(LOG_FILE, "ab", buffering=0)
    popen_kwargs: dict = {
        "cwd": BACKEND,
        "stdin": subprocess.DEVNULL,
        "stdout": log_handle,
        "stderr": subprocess.STDOUT,
        "env": child_env,
    }
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        popen_kwargs["start_new_session"] = True
    process = subprocess.Popen(
        [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--host", HOST, "--port", str(PORT), "--proxy-headers"],
        **popen_kwargs,
    )
    PID_FILE.write_text(str(process.pid))
    log_handle.close()
    for _ in range(30):
        if health():
            print("ARGUS is online.")
            print(f"Open in your browser: {BASE_URL}")
            print(f"Logs: {LOG_FILE}")
            print("First launch: create the initial administrator account in the browser.")
            return 0
        if process.poll() is not None:
            break
        time.sleep(0.5)
    print("ARGUS did not become ready. Recent log output:")
    try:
        print("".join(LOG_FILE.read_text(errors="replace").splitlines(True)[-25:]))
    except OSError:
        pass
    print("Run `argus doctor` to diagnose configuration or dependency issues.")
    return 1


def stop() -> int:
    pid = pid_value()
    if not process_alive(pid):
        PID_FILE.unlink(missing_ok=True)
        print("ARGUS is not running.")
        return 0
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.kill(pid, signal.SIGTERM)
    except Exception as exc:
        print(f"Could not stop ARGUS: {exc}")
        return 1
    for _ in range(20):
        if not process_alive(pid):
            PID_FILE.unlink(missing_ok=True)
            print("ARGUS stopped.")
            return 0
        time.sleep(0.25)
    print("Stop signal sent. The process may still be shutting down.")
    return 0


def status() -> int:
    pid = pid_value()
    if health():
        print(f"ARGUS: RUNNING · {BASE_URL} · PID {pid or 'managed externally'}")
        return 0
    print("ARGUS: STOPPED" if not process_alive(pid) else f"ARGUS: PROCESS {pid} EXISTS BUT API IS UNAVAILABLE")
    print(f"Logs: {LOG_FILE}")
    return 1


def logs() -> int:
    if not LOG_FILE.exists():
        print("No ARGUS log file yet.")
        return 0
    if not IS_WINDOWS:
        try:
            os.execvp("tail", ["tail", "-n", "80", "-f", str(LOG_FILE)])
        except FileNotFoundError:
            pass
    print(LOG_FILE.read_text(errors="replace")[-12000:])
    return 0


def _run_backend_agent_cli(args: list[str]) -> int:
    if not VENV_PY.exists():
        print(f"ARGUS backend venv not found ({VENV_PY}).")
        return 2
    script = """
import argparse, json, sys
from app.core.database import SessionLocal, engine
from app.core.migrations import migrate_schema
from app.models import AITaskPrompt, Investigation
from app.services.ai_mode import AI_MODES, build_task_prompts, execute_task_prompt, serialize_task_prompt
from app.services.decoding import analyze_encodings_and_obfuscation
from app.services.intelligence_engine import ingest_intelligence_record, serialize_intelligence_record
from app.collectors.apps_catalog import search_important_apps
from app.collectors.apps_osint import search_all_play_store
from app.collectors.registry import COLLECTORS
from app.services.dorks import compile_dorks_for_target
from app.services.image_geolocation import analyze_image2location
from app.services.map_intelligence import build_investigation_map_intelligence
from app.services.palantir_fusion import build_palantir_fusion_dossier
from app.services.runner import execute_investigation, schedule_module_runs

migrate_schema(engine)
p = argparse.ArgumentParser(prog="argus ai")
sub = p.add_subparsers(dest="cmd", required=True)
sub.add_parser("list")
sp_mode = sub.add_parser("mode"); sp_mode.add_argument("inv_id", type=int); sp_mode.add_argument("ai_mode", choices=AI_MODES)
sp_bp = sub.add_parser("build-prompts"); sp_bp.add_argument("inv_id", type=int); sp_bp.add_argument("--goal", default=""); sp_bp.add_argument("--app", default="")
sp_tasks = sub.add_parser("tasks"); sp_tasks.add_argument("inv_id", type=int)
sp_pr = sub.add_parser("prompt"); sp_pr.add_argument("inv_id", type=int); sp_pr.add_argument("task_id", type=int)
sp_sub = sub.add_parser("submit"); sp_sub.add_argument("inv_id", type=int); sp_sub.add_argument("task_id", type=int); sp_sub.add_argument("--response", required=True); sp_sub.add_argument("--agent-name", default="argus-cli-agent"); sp_sub.add_argument("--auto-apply", action="store_true")
sp_mod = sub.add_parser("run-module"); sp_mod.add_argument("inv_id", type=int); sp_mod.add_argument("module_id")
sp_img2 = sub.add_parser("image2loc"); sp_img2.add_argument("inv_id", type=int); sp_img2.add_argument("--clue", default="")
sp_map = sub.add_parser("map"); sp_map.add_argument("inv_id", type=int)
sp_fus = sub.add_parser("fusion"); sp_fus.add_argument("inv_id", type=int)
sp_apps = sub.add_parser("apps"); sp_apps.add_argument("query", nargs="?", default="")
sp_play = sub.add_parser("play-live"); sp_play.add_argument("query", nargs="?", default=""); sp_play.add_argument("--limit", type=int, default=20)
sp_dorks = sub.add_parser("dorks"); sp_dorks.add_argument("target"); sp_dorks.add_argument("--type", default="domain"); sp_dorks.add_argument("--category", default=""); sp_dorks.add_argument("--query", default="")
sp_dec = sub.add_parser("decode"); sp_dec.add_argument("text")
sp_ing = sub.add_parser("ingest"); sp_ing.add_argument("inv_id", type=int); sp_ing.add_argument("--title", default="CLI Ingested Record"); sp_ing.add_argument("--content", required=True); sp_ing.add_argument("--platform", default="cli")

ns = p.parse_args(sys.argv[1:])
with SessionLocal() as db:
    if ns.cmd == "list":
        rows = db.query(Investigation).order_by(Investigation.updated_at.desc()).limit(30).all()
        print(json.dumps([{"id": r.id, "title": r.title, "target": r.target, "target_type": r.target_type, "status": r.status, "ai_mode": getattr(r, "ai_mode", "hybrid")} for r in rows], indent=2))
    elif ns.cmd == "apps":
        print(json.dumps(search_important_apps(ns.query, limit=50), indent=2))
    elif ns.cmd == "play-live":
        print(json.dumps(search_all_play_store(ns.query, limit=ns.limit), indent=2))
    elif ns.cmd == "dorks":
        print(json.dumps(compile_dorks_for_target(ns.target, target_type=ns.type, category=ns.category, query=ns.query), indent=2))
    elif ns.cmd == "decode":
        print(json.dumps(analyze_encodings_and_obfuscation(ns.text), indent=2))
    else:
        inv = db.query(Investigation).filter_by(id=ns.inv_id).first()
        if not inv:
            print(f"Investigation #{ns.inv_id} not found", file=sys.stderr); raise SystemExit(1)
        if ns.cmd == "ingest":
            rec = ingest_intelligence_record(db, owner_id=inv.owner_id, investigation=inv, title=ns.title, raw_content=ns.content, source_platform=ns.platform)
            print(json.dumps(serialize_intelligence_record(db, rec, include_attributes=True), indent=2))
        elif ns.cmd == "mode":
            inv.ai_mode = ns.ai_mode; db.commit()
            print(json.dumps({"investigation_id": inv.id, "ai_mode": inv.ai_mode}, indent=2))
        elif ns.cmd == "build-prompts":
            rows = build_task_prompts(db, inv, custom_goal=ns.goal, target_app=ns.app)
            print(json.dumps([{"id": r.id, "task_key": r.task_key, "title": r.title, "status": r.status} for r in rows], indent=2))
        elif ns.cmd == "tasks":
            rows = db.query(AITaskPrompt).filter_by(investigation_id=inv.id).order_by(AITaskPrompt.id.desc()).all()
            print(json.dumps([{"id": r.id, "task_key": r.task_key, "title": r.title, "target_app": r.target_app, "status": r.status, "executed_by": r.executed_by} for r in rows], indent=2))
        elif ns.cmd == "prompt":
            row = db.query(AITaskPrompt).filter_by(id=ns.task_id, investigation_id=inv.id).first()
            if not row:
                print(f"Prompt #{ns.task_id} not found", file=sys.stderr); raise SystemExit(1)
            print(row.prompt_text)
        elif ns.cmd == "submit":
            row = db.query(AITaskPrompt).filter_by(id=ns.task_id, investigation_id=inv.id).first()
            if not row:
                print(f"Prompt #{ns.task_id} not found", file=sys.stderr); raise SystemExit(1)
            res = execute_task_prompt(db, inv, row, via="agent", agent_name=ns.agent_name, response_text=ns.response, auto_apply=ns.auto_apply)
            print(json.dumps(res, indent=2))
        elif ns.cmd == "run-module":
            if ns.module_id not in COLLECTORS:
                print(f"Unknown module {ns.module_id}", file=sys.stderr); raise SystemExit(1)
            schedule_module_runs(db, inv, [ns.module_id])
            execute_investigation(inv.id, [ns.module_id])
            db.refresh(inv)
            print(json.dumps({"investigation_id": inv.id, "module_id": ns.module_id, "status": inv.status}, indent=2))
        elif ns.cmd == "image2loc":
            res = analyze_image2location(db, inv, clues={"landmark": ns.clue} if ns.clue else {}, run_external_lookups=True)
            print(json.dumps(res, indent=2))
        elif ns.cmd == "map":
            print(json.dumps(build_investigation_map_intelligence(db, inv), indent=2))
        elif ns.cmd == "fusion":
            print(json.dumps(build_palantir_fusion_dossier(db, inv), indent=2))
"""
    proc = subprocess.run([str(VENV_PY), "-c", script, *args], cwd=BACKEND)
    return proc.returncode


def run_mcp() -> int:
    if not VENV_PY.exists():
        print(f"ARGUS backend venv not found ({VENV_PY}).", file=sys.stderr)
        return 2
    proc = subprocess.run([str(VENV_PY), "-m", "app.mcp_server"], cwd=BACKEND)
    return proc.returncode


def reset_password_cli(args: list[str]) -> int:
    if not VENV_PY.exists():
        print(f"ARGUS backend venv not found ({VENV_PY}).", file=sys.stderr)
        return 2
    if not args or args[0] in {"-h", "--help"}:
        print("Usage: argus reset-password <email-or-argus>")
        return 2
    import getpass
    email_input = args[0].strip().lower()
    pw = getpass.getpass("New password (min 12 chars, letters + digits): ")
    confirm = getpass.getpass("Confirm new password: ")
    if pw != confirm:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    if len(pw) < 12 or not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        print("Password must be at least 12 characters and include letters and numbers.", file=sys.stderr)
        return 1
    script = """
import os, sys
from sqlalchemy import func
from app.core.database import SessionLocal, engine
from app.core.migrations import migrate_schema
from app.core.security import hash_password, revoke_user_sessions
from app.models import AuditLog, User

migrate_schema(engine)
email_in = sys.argv[1].strip().lower()
lookup = "argus@localhost" if email_in == "argus" else email_in
pw = os.environ["ARGUS_RESET_PW"]
with SessionLocal() as db:
    user = db.query(User).filter(func.lower(User.email) == lookup, User.is_guest.is_(False)).first()
    if not user:
        print(f"Account not found: {lookup}", file=sys.stderr)
        raise SystemExit(1)
    user.password_hash = hash_password(pw)
    user.must_change_password = False
    user.auth_token_version += 1
    revoke_user_sessions(db, user.id, reason="cli_password_reset")
    db.add(AuditLog(user_id=user.id, action="auth.cli_password_reset", resource_type="user", resource_id=str(user.id), details="{}"))
    db.commit()
    print(f"Password updated and existing sessions revoked for {user.email}.")
"""
    env = os.environ.copy()
    env["ARGUS_RESET_PW"] = pw
    proc = subprocess.run([str(VENV_PY), "-c", script, email_input], cwd=BACKEND, env=env)
    return proc.returncode


def main() -> int:
    command = sys.argv[1].lower() if len(sys.argv) > 1 else "start"
    flags = {arg.lower() for arg in sys.argv[2:]}
    if command in {"start", "init", "up"}:
        return start()
    if command in {"stop", "down"}:
        return stop()
    if command == "restart":
        stop()
        return start()
    if command == "status":
        return status()
    if command in {"logs", "log"}:
        return logs()
    if command == "doctor":
        return doctor(as_json="--json" in flags, auto_fix="--fix" in flags)
    if command == "repair":
        return repair()
    if command == "ai":
        return _run_backend_agent_cli(sys.argv[2:])
    if command == "mcp":
        return run_mcp()
    if command == "reset-password":
        return reset_password_cli(sys.argv[2:])
    if command in {"help", "-h", "--help"}:
        print(
            "ARGUS local controller\n\n"
            "Usage: argus [start|init|stop|restart|status|logs|doctor|repair|reset-password|ai|mcp|help]\n\n"
            "  argus doctor [--fix] [--json]                                              Diagnose Python, venv, cryptography, .env, DB, and port\n"
            "  argus repair                                                              Safely migrate legacy local Termux .env (creates backup)\n"
            "  argus reset-password <email>                                              Reset a local account password\n"
            "  argus ai list|mode|build-prompts|tasks|prompt|submit|run-module|apps|map  Interact with ARGUS AI Mode via agent CLI\n"
            "  argus mcp                                                            Start stdio MCP server for AI agents\n"
        )
        return 0
    print(f"Unknown command: {command}. Run 'argus help'.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
