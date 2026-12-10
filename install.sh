#!/usr/bin/env bash
# Install or safely upgrade ARGUS into ~/.argus (or $ARGUS_HOME) and expose `argus`.
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ARGUS_HOME="${ARGUS_HOME:-$HOME/.argus}"
PREFIX_BIN="${PREFIX:-$HOME/.local}/bin"

fail() {
  printf '\n[ARGUS] ERROR: %s\n' "$1" >&2
  if [ -n "${2:-}" ]; then
    printf '[ARGUS] Recommended fix: %s\n' "$2" >&2
  fi
  exit 1
}

printf '\n  ARGUS OSINT — Installer & Upgrader\n  Source: %s\n  Install: %s\n\n' "$SOURCE_DIR" "$ARGUS_HOME"

printf '[ARGUS] Detecting Termux...\n'
IS_TERMUX=0
if [ -n "${TERMUX_VERSION:-}" ] || [ "${PREFIX:-}" = "/data/data/com.termux/files/usr" ] || [ -d "/data/data/com.termux/files/usr" ]; then
  IS_TERMUX=1
  printf '[ARGUS] Termux environment detected (%s).\n' "${TERMUX_VERSION:-PREFIX=${PREFIX:-/data/data/com.termux/files/usr}}"
else
  printf '[ARGUS] Standard POSIX environment detected (%s).\n' "$(uname -s 2>/dev/null || echo unknown)"
fi

printf '[ARGUS] Checking native dependencies...\n'
PYTHON_BIN=""
for candidate in python python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PYTHON_BIN="$candidate"
    break
  fi
done
if [ -z "$PYTHON_BIN" ]; then
  fail "Python is not installed." "Install Python 3.11+ (Termux: \`pkg install -y python\`)."
fi
for cmd in node npm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    fail "Missing command: $cmd." "Install Node.js LTS (Termux: \`pkg install -y nodejs-lts\`)."
  fi
done

if [ "$IS_TERMUX" -eq 1 ]; then
  if ! command -v pkg >/dev/null 2>&1; then
    fail "Termux package manager \`pkg\` not found." "Ensure Termux is installed from a trusted source."
  fi
  if ! "$PYTHON_BIN" -c 'import cryptography' >/dev/null 2>&1; then
    printf '[ARGUS] Installing native Termux python-cryptography...\n'
    if ! pkg install -y python-cryptography; then
      fail "Failed to install native Termux package \`python-cryptography\`." "Run \`pkg update && pkg install -y python-cryptography\` and rerun \`bash install.sh\`."
    fi
  fi
fi

printf '[ARGUS] Validating cryptography...\n'
if [ "$IS_TERMUX" -eq 1 ]; then
  CRYPTO_CHECK="$("$PYTHON_BIN" - <<'PY' 2>&1
import sys
try:
    import cryptography
    from cryptography.fernet import Fernet
except Exception as exc:
    print(f"IMPORT_ERROR:{exc}")
    sys.exit(2)

ver = getattr(cryptography, "__version__", "")
parts = ver.split(".")
try:
    major = int(parts[0])
except (ValueError, IndexError):
    print(f"VERSION_PARSE_ERROR:{ver}")
    sys.exit(3)

if major < 50 or major >= 52:
    print(f"INCOMPATIBLE_VERSION:{ver}")
    sys.exit(4)

k = Fernet.generate_key()
f = Fernet(k)
assert f.decrypt(f.encrypt(b"argus-termux-crypto")) == b"argus-termux-crypto"
print(f"OK:{ver}:{getattr(cryptography, '__file__', '')}")
PY
)" || {
    case "$CRYPTO_CHECK" in
      INCOMPATIBLE_VERSION:*)
        VER="${CRYPTO_CHECK#INCOMPATIBLE_VERSION:}"
        fail "Termux native python-cryptography version $VER is outside ARGUS's supported range (>=50.0.0,<52.0)." \
             "Upgrade Termux \`python-cryptography\` to a compatible 50.x/51.x release (`pkg install -y python-cryptography`)."
        ;;
      *)
        fail "Native Termux cryptography validation failed ($CRYPTO_CHECK)." \
             "Run \`pkg install -y python-cryptography\` and verify \`python -c 'import cryptography; from cryptography.fernet import Fernet'\`."
        ;;
    esac
  }
  printf '[ARGUS] Native system cryptography verified (%s).\n' "$CRYPTO_CHECK"
fi

# Preserve existing installation data, .env, logs, run, and compatible .venv while updating source.
mkdir -p "$ARGUS_HOME" "$PREFIX_BIN" "$ARGUS_HOME/backend/data" "$ARGUS_HOME/logs" "$ARGUS_HOME/run"
SRC_REAL="$(cd "$SOURCE_DIR" && pwd -P)"
DST_REAL="$(cd "$ARGUS_HOME" && pwd -P)"
if [ "$SRC_REAL" != "$DST_REAL" ]; then
  for item in backend frontend docs scripts docker-compose.yml Dockerfile nginx .env.example README.md DEVELOPMENT_STATUS.md CHANGELOG.md argus_cli.py; do
    if [ -e "$SOURCE_DIR/$item" ]; then
      if [ "$item" = "backend" ]; then
        mkdir -p "$ARGUS_HOME/backend"
        for bitem in app alembic alembic.ini data requirements.txt requirements.lock requirements-dev.txt requirements-dev.lock requirements-postgres.txt .env.example tests; do
          if [ -e "$SOURCE_DIR/backend/$bitem" ]; then
            if [ -d "$SOURCE_DIR/backend/$bitem" ]; then
              mkdir -p "$ARGUS_HOME/backend/$bitem"
              if [ "$bitem" = "data" ]; then
                # Preserve user's argus.db and uploads/ while refreshing bundled catalog assets.
                if [ -f "$SOURCE_DIR/backend/data/play_packages_catalog.json.gz" ]; then
                  cp -f "$SOURCE_DIR/backend/data/play_packages_catalog.json.gz" "$ARGUS_HOME/backend/data/"
                fi
              else
                cp -a "$SOURCE_DIR/backend/$bitem/." "$ARGUS_HOME/backend/$bitem/"
              fi
            else
              cp -f "$SOURCE_DIR/backend/$bitem" "$ARGUS_HOME/backend/$bitem"
            fi
          fi
        done
      elif [ "$item" = "frontend" ]; then
        mkdir -p "$ARGUS_HOME/frontend"
        for fitem in src public index.html package.json package-lock.json postcss.config.js tailwind.config.js tsconfig.json tsconfig.node.json vercel.json vite.config.ts vite.config.d.ts; do
          if [ -e "$SOURCE_DIR/frontend/$fitem" ]; then
            if [ -d "$SOURCE_DIR/frontend/$fitem" ]; then
              mkdir -p "$ARGUS_HOME/frontend/$fitem"
              cp -a "$SOURCE_DIR/frontend/$fitem/." "$ARGUS_HOME/frontend/$fitem/"
            else
              cp -f "$SOURCE_DIR/frontend/$fitem" "$ARGUS_HOME/frontend/$fitem"
            fi
          fi
        done
      elif [ -d "$SOURCE_DIR/$item" ]; then
        mkdir -p "$ARGUS_HOME/$item"
        cp -a "$SOURCE_DIR/$item/." "$ARGUS_HOME/$item/"
      else
        cp -f "$SOURCE_DIR/$item" "$ARGUS_HOME/$item"
      fi
    fi
  done
fi

VENV_DIR="$ARGUS_HOME/backend/.venv"
VENV_PY="$VENV_DIR/bin/python"

if [ "$IS_TERMUX" -eq 1 ]; then
  REBUILD_VENV=0
  if [ ! -d "$VENV_DIR" ] || [ ! -x "$VENV_PY" ]; then
    REBUILD_VENV=1
  elif [ ! -f "$VENV_DIR/pyvenv.cfg" ] || ! grep -qiE '^include-system-site-packages\s*=\s*true' "$VENV_DIR/pyvenv.cfg"; then
    printf '[ARGUS] Existing Termux virtualenv lacks --system-site-packages; rebuilding venv safely (user data and .env preserved)...\n'
    rm -rf "$VENV_DIR"
    REBUILD_VENV=1
  fi
  if [ "$REBUILD_VENV" -eq 1 ]; then
    "$PYTHON_BIN" -m venv --system-site-packages "$VENV_DIR" || fail "Failed to create Termux virtualenv." "Ensure \`python\` package is intact."
  fi

  # Remove any stale pip-compiled cryptography inside .venv so Termux's native python-cryptography is never shadowed.
  for stale_crypto in "$VENV_DIR"/lib/python*/site-packages/cryptography*; do
    if [ -e "$stale_crypto" ]; then
      rm -rf "$stale_crypto"
    fi
  done

  # Install remaining dependencies while excluding `cryptography` so pip never attempts a source build on Termux.
  REQ_TMP="$(mktemp "${TMPDIR:-/tmp}/argus-termux-req.XXXXXX.txt")"
  trap 'rm -f "$REQ_TMP"' EXIT
  grep -viE '^\s*cryptography([<>=!~ ]|$)' "$ARGUS_HOME/backend/requirements.txt" > "$REQ_TMP"
  if ! "$VENV_PY" -m pip install -r "$REQ_TMP"; then
    fail "Failed to install Python dependencies inside $VENV_DIR." "Check network connectivity and run \`bash install.sh\` again."
  fi
else
  if [ ! -d "$VENV_DIR" ] || [ ! -x "$VENV_PY" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR" || fail "Failed to create Python virtualenv." "Ensure python3-venv is installed."
  fi
  if ! "$VENV_PY" -m pip install -r "$ARGUS_HOME/backend/requirements.txt"; then
    fail "Failed to install Python dependencies inside $VENV_DIR." "Check Python toolchain and rerun \`bash install.sh\`."
  fi
fi

# Verify cryptography and Fernet inside the actual ARGUS virtual environment.
if ! "$VENV_PY" -c 'import cryptography; from cryptography.fernet import Fernet; k = Fernet.generate_key(); f = Fernet(k); assert f.decrypt(f.encrypt(b"argus-ok")) == b"argus-ok"'; then
  fail "Cryptography and Fernet failed validation inside $VENV_DIR." \
       "On Termux run: \`pkg install -y python-cryptography\` and remove $VENV_DIR then rerun \`bash install.sh\`."
fi

printf '[ARGUS] Checking environment configuration...\n'
if ! (cd "$ARGUS_HOME/backend" && "$VENV_PY" -m app.core.env_migration --migrate --env-file "$ARGUS_HOME/backend/.env"); then
  fail "Environment configuration in $ARGUS_HOME/backend/.env could not be validated or safely migrated." \
       "Run \`argus doctor\` or inspect $ARGUS_HOME/backend/.env."
fi
if ! (cd "$ARGUS_HOME/backend" && "$VENV_PY" -c 'from app.core.config import Settings; s = Settings(); print(f"Config OK: env={s.environment}, trusted_hosts={s.trusted_host_list}")'); then
  fail "Settings validation failed for $ARGUS_HOME/backend/.env." "Run \`argus doctor\` or \`argus repair\`."
fi

printf '[ARGUS] Building frontend...\n'
(
  cd "$ARGUS_HOME/frontend"
  if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ] 2>/dev/null; then
    npm install --no-audit --no-fund
  fi
  if command -v termux-fix-shebang >/dev/null 2>&1; then
    termux-fix-shebang "$ARGUS_HOME/frontend/node_modules/.bin/"* 2>/dev/null || true
  fi
  npm run build
) || fail "Frontend build failed." "Run \`(cd $ARGUS_HOME/frontend && npm install && npm run build)\` to inspect the npm/Vite error."

if [ ! -f "$ARGUS_HOME/frontend/dist/index.html" ]; then
  fail "Frontend build output missing ($ARGUS_HOME/frontend/dist/index.html)." "Run \`(cd $ARGUS_HOME/frontend && npm run build)\`."
fi

cat > "$PREFIX_BIN/argus" <<WRAPPER
#!/usr/bin/env bash
export ARGUS_HOME="$ARGUS_HOME"
exec "$PYTHON_BIN" "$ARGUS_HOME/argus_cli.py" "\$@"
WRAPPER
chmod 755 "$PREFIX_BIN/argus"
chmod 755 "$ARGUS_HOME/argus_cli.py"
if command -v termux-fix-shebang >/dev/null 2>&1; then
  termux-fix-shebang "$PREFIX_BIN/argus" "$ARGUS_HOME/argus_cli.py" 2>/dev/null || true
fi

# Final end-to-end runtime verification (without mutating user DB beyond safe schema check).
(
  cd "$ARGUS_HOME/backend"
  "$VENV_PY" - <<'PY'
from cryptography.fernet import Fernet
from app.core.config import settings
from app.core.database import engine
from app.core.migrations import migrate_schema
import app.main  # noqa: F401

k = Fernet.generate_key()
assert Fernet(k).decrypt(Fernet(k).encrypt(b"verify")) == b"verify"
migrate_schema(engine)
print(f"Verified app={app.main.app.title} env={settings.environment}")
PY
) || fail "Final ARGUS backend verification failed." "Run \`argus doctor\` to see detailed diagnostics."

printf '[ARGUS] Installation verified successfully.\n\n'
printf 'Start ARGUS with:\n  argus\n\nThen open http://127.0.0.1:8000 in your browser.\nOther commands: argus status | stop | restart | logs | doctor | repair\n\n'
