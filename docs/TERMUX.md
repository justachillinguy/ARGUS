# Install ARGUS in Termux

## Before running

1. Download `ARGUS_OSINT.zip` to the Android Downloads folder.
2. Open Termux (use a current Termux build from a trusted source).
3. Paste this as one command:

```bash
pkg update -y && pkg install -y python nodejs-lts rust clang make pkg-config libffi openssl unzip && termux-setup-storage && unzip -o ~/storage/downloads/ARGUS_OSINT.zip -d ~ && cd ~/argus && bash install.sh && argus
```

The installer copies the project to `~/.argus`, builds the React frontend, installs the Python dependencies in a virtual environment and adds the `argus` command to Termux's executable path. The final `argus` runs the service.

Open this address in Android Chrome or another browser:

```text
http://127.0.0.1:8000
```

Create the first administrator account. Registration closes after the first account is created.

## Commands

```bash
argus          # start ARGUS (default command)
argus status   # check whether the API is responding
argus stop     # stop the local service
argus restart  # restart the service
argus logs     # follow the application log
argus help     # show commands
```

## Data and configuration locations

- Application source: `~/.argus/`
- SQLite database: `~/.argus/backend/data/argus.db`
- Backend environment: `~/.argus/backend/.env`
- Service log: `~/.argus/logs/argus.log`
- PID file: `~/.argus/run/argus.pid`

Back up the database file and `.env` separately. Keep the `.env` private because it contains the signing secret and may contain provider API keys.

## Termux notes

- Keep Termux running while using ARGUS; Android may suspend or terminate background processes under battery optimization.
- The service binds to `127.0.0.1` by default and is not reachable by other devices on your network.
- The initial npm/Python installation needs an internet connection and may use substantial storage for the frontend dependencies.
- If a package fails to compile on your device, capture the complete error with `argus logs` or rerun the failing package command. Do not run ARGUS as root.
