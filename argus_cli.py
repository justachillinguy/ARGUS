#!/usr/bin/env python3
"""ARGUS local service controller (cross-platform: Linux, Termux, macOS, Windows)."""
from __future__ import annotations
import os
import signal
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
IS_WINDOWS = os.name == "nt"
VENV_PY = BACKEND / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
UVICORN = BACKEND / ".venv" / ("Scripts/uvicorn.exe" if IS_WINDOWS else "bin/uvicorn")
HOST = os.environ.get("ARGUS_HOST", "127.0.0.1")
PORT = int(os.environ.get("ARGUS_PORT", "8000"))
BASE_URL = f"http://{HOST}:{PORT}"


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


def start() -> int:
    if not UVICORN.exists():
        print(f"ARGUS is not installed yet (missing {UVICORN}).")
        return 2
    if health():
        print(f"ARGUS is already running: {BASE_URL}")
        return 0
    old_pid = pid_value()
    if process_alive(old_pid):
        print(f"A process with PID {old_pid} exists but the API is not responding. Check: {LOG_FILE}")
        return 1
    RUN.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    backend_data = BACKEND / "data"
    backend_data.mkdir(parents=True, exist_ok=True)
    log_handle = open(LOG_FILE, "ab", buffering=0)
    popen_kwargs: dict = {
        "cwd": BACKEND,
        "stdin": subprocess.DEVNULL,
        "stdout": log_handle,
        "stderr": subprocess.STDOUT,
        "env": os.environ.copy(),
    }
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        popen_kwargs["start_new_session"] = True
    process = subprocess.Popen(
        [str(UVICORN), "app.main:app", "--host", HOST, "--port", str(PORT), "--proxy-headers"],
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
    if command == "ai":
        return _run_backend_agent_cli(sys.argv[2:])
    if command == "mcp":
        return run_mcp()
    if command == "reset-password":
        return reset_password_cli(sys.argv[2:])
    if command in {"help", "-h", "--help"}:
        print(
            "ARGUS local controller\n\n"
            "Usage: argus [start|init|stop|restart|status|logs|reset-password|ai|mcp|help]\n\n"
            "  argus reset-password <email>                                         Reset a local account password\n"
            "  argus ai list|mode|build-prompts|tasks|prompt|submit|run-module|apps   Interact with ARGUS AI Mode via agent CLI\n"
            "  argus mcp                                                            Start stdio MCP server for AI agents\n"
        )
        return 0
    print(f"Unknown command: {command}. Run 'argus help'.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
