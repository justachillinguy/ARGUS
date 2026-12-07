#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
python -m compileall -q "$ROOT/backend/app" "$ROOT/backend/tests"
(cd "$ROOT/backend" && pytest -q)
if [ -d "$ROOT/frontend/node_modules" ]; then
  (cd "$ROOT/frontend" && npm run build)
else
  echo "Frontend dependencies are not installed; run npm install in frontend/ to execute the frontend build."
fi
