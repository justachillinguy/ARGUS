#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

printf '\n== Backend: compile and tests ==\n'
python -m compileall -q backend/app backend/tests
(cd backend && pytest -q)

printf '\n== Python production dependency audit ==\n'
if command -v pip-audit >/dev/null 2>&1; then
  pip-audit -r backend/requirements.lock
else
  printf 'SKIP: pip-audit is not installed. Install it with `python -m pip install pip-audit` to run the Python SCA check.\n'
fi

printf '\n== Frontend: clean install, audit, tests and build ==\n'
(cd frontend && npm ci && npm audit --audit-level=moderate && npm test && npm run build)

printf '\nAll available local checks completed. Docker/runtime, browser E2E, accessibility, live providers, backup/restore and deployment checks are not part of this script.\n'
