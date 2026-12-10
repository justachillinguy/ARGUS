#!/usr/bin/env bash
# Install ARGUS into ~/.argus and expose the `argus` command in Termux.
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ARGUS_HOME="${ARGUS_HOME:-$HOME/.argus}"
PREFIX_BIN="${PREFIX:-$HOME/.local}/bin"

printf '\n  ARGUS OSINT — Termux installer\n  Source: %s\n  Install: %s\n\n' "$SOURCE_DIR" "$ARGUS_HOME"

for cmd in python node npm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    printf 'Missing command: %s. Install Termux packages: python nodejs-lts\n' "$cmd" >&2
    exit 1
  fi
done

mkdir -p "$ARGUS_HOME" "$PREFIX_BIN"
# Copy source while keeping the local database, virtualenv and env file on upgrades.
for item in backend frontend docs scripts docker-compose.yml Dockerfile nginx .env.example README.md DEVELOPMENT_STATUS.md argus_cli.py; do
  if [ -e "$SOURCE_DIR/$item" ]; then
    if [ -d "$SOURCE_DIR/$item" ]; then
      mkdir -p "$ARGUS_HOME/$item"
      cp -a "$SOURCE_DIR/$item/." "$ARGUS_HOME/$item/"
    else
      cp -f "$SOURCE_DIR/$item" "$ARGUS_HOME/$item"
    fi
  fi
done

if [ ! -d "$ARGUS_HOME/backend/.venv" ]; then
  python -m venv "$ARGUS_HOME/backend/.venv"
fi
# Install only ARGUS's pinned application dependencies; do not upgrade Termux packages or pip tooling.
"$ARGUS_HOME/backend/.venv/bin/python" -m pip install -r "$ARGUS_HOME/backend/requirements.txt"

(cd "$ARGUS_HOME/frontend" && npm install --no-audit --no-fund)
if command -v termux-fix-shebang >/dev/null 2>&1; then
  termux-fix-shebang "$ARGUS_HOME/frontend/node_modules/.bin/"*
fi
(cd "$ARGUS_HOME/frontend" && npm run build)

mkdir -p "$ARGUS_HOME/backend/data" "$ARGUS_HOME/logs" "$ARGUS_HOME/run"
if [ ! -f "$ARGUS_HOME/backend/.env" ]; then
  SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
  cat > "$ARGUS_HOME/backend/.env" <<ENVVARS
ENVIRONMENT=development
ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true
ALLOW_PUBLIC_REGISTRATION=true
GUEST_ENABLED=true
GUEST_RETENTION_DAYS=7
SECRET_KEY=$SECRET
DATABASE_URL=sqlite:///./data/argus.db
TRUSTED_HOSTS=127.0.0.1,localhost
CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000
MAX_HTTP_RESPONSE_BYTES=2500000
ENVVARS
  chmod 600 "$ARGUS_HOME/backend/.env"
fi

cat > "$PREFIX_BIN/argus" <<WRAPPER
#!/usr/bin/env bash
export ARGUS_HOME="$ARGUS_HOME"
exec python "$ARGUS_HOME/argus_cli.py" "\$@"
WRAPPER
chmod 755 "$PREFIX_BIN/argus"
chmod 755 "$ARGUS_HOME/argus_cli.py"
if command -v termux-fix-shebang >/dev/null 2>&1; then
  termux-fix-shebang "$PREFIX_BIN/argus" "$ARGUS_HOME/argus_cli.py"
fi

printf '\nInstallation complete.\n\nStart ARGUS with:\n  argus\n\nThen open http://127.0.0.1:8000 in your browser.\nOther commands: argus status | stop | restart | logs\n\n'
