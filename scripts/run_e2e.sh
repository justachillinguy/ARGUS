#!/usr/bin/env bash
# Run browser flows against an isolated SQLite workspace and the built frontend.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
workspace="$(mktemp -d)"
port="${ARGUS_E2E_PORT:-18019}"
python_bin="${PYTHON:-python}"
server_pid=''
cleanup() {
  if [[ -n "$server_pid" ]]; then
    kill "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
  rm -rf -- "$workspace"
}
trap cleanup EXIT
test -f "$root/frontend/dist/index.html"
export ARGUS_E2E_URL="http://127.0.0.1:$port"
(
  cd "$root/backend"
  export ARGUS_IGNORE_DOTENV=1 ENVIRONMENT=development SECRET_KEY=argus-e2e-synthetic-key-for-local-test-only
  export DATABASE_URL="sqlite:///$workspace/test.db" ARGUS_DATA_DIR="$workspace/data"
  export ARGUS_BOOTSTRAP_DEFAULT_ADMIN=false ALLOW_PUBLIC_REGISTRATION=true GUEST_ENABLED=true TRUSTED_HOSTS=127.0.0.1,localhost
  exec "$python_bin" -m uvicorn app.main:app --host 127.0.0.1 --port "$port"
) > "$workspace/backend.log" 2>&1 &
server_pid=$!
for _ in {1..40}; do
  if ! kill -0 "$server_pid" 2>/dev/null; then
    cat "$workspace/backend.log" >&2
    exit 1
  fi
  if curl --noproxy 127.0.0.1 -fsS "$ARGUS_E2E_URL/api/health" >/dev/null 2>&1; then
    if (cd "$root/e2e" && npm test); then
      exit 0
    fi
    tail -n 120 "$workspace/backend.log" >&2
    exit 1
  fi
  sleep .25
done
cat "$workspace/backend.log" >&2
exit 1
