#!/usr/bin/env bash
# Start ARGUS and its optional loopback-only SearXNG search profile.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required only for this optional SearXNG profile; ARGUS core remains usable without it." >&2
  exit 1
fi
if [ ! -f .env ]; then
  echo "Copy .env.example to .env and configure the required production secrets first." >&2
  exit 1
fi
if [ ! -f .searxng-secret ]; then
  python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > .searxng-secret
  chmod 600 .searxng-secret
fi
export SEARXNG_SECRET="$(cat .searxng-secret)"
export SEARXNG_URL="http://searxng:8080"
export SEARXNG_ALLOW_PRIVATE_NETWORK=true

docker compose --profile search up -d db searxng argus

echo "Started loopback-only SearXNG at http://127.0.0.1:${SEARXNG_HOST_PORT:-8080} and ARGUS at http://127.0.0.1:8000."
echo "Check service health with: docker compose --profile search ps"
