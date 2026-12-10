#!/usr/bin/env bash
# Mirror Vercel static frontend + separate API on loopback; never use .env or a real DB.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
argus_python="${ARGUS_TEST_PYTHON:-$root/backend/.venv/bin/python}"
api_port="${ARGUS_TEST_API_PORT:-18019}"
frontend_port="${ARGUS_TEST_FRONTEND_PORT:-14173}"

test -x "$argus_python" || { echo 'Set ARGUS_TEST_PYTHON to a Python environment with backend/requirements.txt installed.' >&2; exit 1; }
argus_python="$(cd -- "$(dirname -- "$argus_python")" && pwd)/$(basename -- "$argus_python")"
for port in "$api_port" "$frontend_port"; do
  [[ "$port" =~ ^[0-9]+$ ]] || { echo 'Ports must be numeric.' >&2; exit 1; }
done
"$argus_python" - "$api_port" "$frontend_port" <<'PY'
import socket
import sys
a, b = map(int, sys.argv[1:])
assert a != b and all(1024 <= p <= 65535 for p in (a, b)), 'Use distinct unprivileged ports.'
for p in (a, b):
    with socket.socket() as sock:
        try:
            sock.bind(('127.0.0.1', p))
        except OSError as exc:
            raise SystemExit(f'Port {p} is unavailable; choose another.') from exc
PY

work="$(mktemp -d)"
api_pid=''
front_pid=''
cleanup() {
  for pid in "$front_pid" "$api_pid"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
  done
  rm -rf -- "$work"
}
trap cleanup EXIT
api_origin="http://127.0.0.1:$api_port"
front_origin="http://127.0.0.1:$frontend_port"
VITE_API_BASE="$api_origin" npm --prefix "$root/frontend" run build
(
  cd -- "$root/backend"
  export ARGUS_IGNORE_DOTENV=1 ENVIRONMENT=development
  export ARGUS_DATA_DIR="$work/data"
  export DATABASE_URL="sqlite:///$work/preview.sqlite"
  export SECRET_KEY="$("$argus_python" -c 'import secrets; print(secrets.token_urlsafe(48))')"
  export ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false GUEST_ENABLED=true ALLOW_PUBLIC_REGISTRATION=true
  export TRUSTED_HOSTS=127.0.0.1 CORS_ORIGINS="$front_origin"
  export ENABLE_ACTIVE_PORT_CHECKS=false
  exec "$argus_python" -m uvicorn app.main:app --host 127.0.0.1 --port "$api_port"
) >"$work/backend.log" 2>&1 &
api_pid=$!
(
  cd -- "$root/frontend"
  exec node ./node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port "$frontend_port" --strictPort
) >"$work/frontend.log" 2>&1 &
front_pid=$!

wait_ready() {
  local url="$1" pid="$2" log="$3"
  for ((i=0;i<60;i++)); do
    kill -0 "$pid" 2>/dev/null || break
    if curl --noproxy '*' -fsS --max-time 1 "$url" >/dev/null 2>&1; then return; fi
    sleep 1
  done
  cat "$log" >&2
  echo "Failed to start $url" >&2
  return 1
}
wait_ready "$api_origin/api/health" "$api_pid" "$work/backend.log"
wait_ready "$front_origin/" "$front_pid" "$work/frontend.log"
env -u VERCEL_AUTOMATION_BYPASS_SECRET ARGUS_PREVIEW_LOCAL=1 ARGUS_PREVIEW_TEST_DATABASE=isolated \
  ARGUS_PREVIEW_URL="$front_origin" ARGUS_PREVIEW_API_ORIGIN="$api_origin" \
  npm --prefix "$root/e2e" run test:preview
