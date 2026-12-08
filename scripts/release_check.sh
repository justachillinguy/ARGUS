#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -n "${PYTHON:-}" ]]; then
  PYTHON_BIN="$PYTHON"
elif [[ -x "$ROOT/backend/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT/backend/.venv/bin/python"
else
  PYTHON_BIN="python"
fi

if ! "$PYTHON_BIN" -c 'import pytest' >/dev/null 2>&1; then
  printf 'ERROR: pytest is not installed for %s. Install backend/requirements-dev.lock first.\n' "$PYTHON_BIN" >&2
  exit 1
fi
if ! "$PYTHON_BIN" -c 'import pip_audit' >/dev/null 2>&1; then
  printf 'ERROR: pip-audit is required for release checks. Install it into the selected Python environment.\n' >&2
  exit 1
fi

printf '\n== Backend: compile and complete test suite ==\n'
"$PYTHON_BIN" -m compileall -q backend/app backend/tests
(cd backend && "$PYTHON_BIN" -m pytest -q)

printf '\n== Backend: focused security, portability, graph, search and lifecycle regression suites ==\n'
(cd backend && "$PYTHON_BIN" -m pytest -q \
  tests/test_security.py \
  tests/test_auth_lifecycle.py \
  tests/test_safe_http.py \
  tests/test_production_configuration.py \
  tests/test_targets.py \
  tests/test_api.py \
  tests/test_portability.py \
  tests/test_portability_attachments.py \
  tests/test_task_leases_events.py \
  tests/test_search_fabric_api.py \
  tests/test_graph_intelligence_51.py)

printf '\n== Python production dependency audit (required) ==\n'
"$PYTHON_BIN" -m pip_audit -r backend/requirements.lock

printf '\n== Frontend: clean locked install, dependency audit, tests and TypeScript/production build ==\n'
(cd frontend && npm ci && npm audit --audit-level=moderate && \
  node -e 'const c=JSON.parse(require("node:fs").readFileSync("vercel.json", "utf8")); if (c.installCommand !== "npm ci" || c.buildCommand !== "npm test && npm run build" || c.outputDirectory !== "dist") { console.error("Vercel install/test/build/output gate is misconfigured"); process.exit(1) }' && \
  npm test && npm run build)

printf '\nAll automated release checks passed. This script does not verify live providers, Docker/PostgreSQL runtime, Vercel deployment, browser E2E/accessibility, or backup/restore.\n'
