# Install ARGUS in Termux

## Before running

1. Download the repository ZIP (named `ARGUS_OSINT.zip` below) to Android's Downloads folder.
2. Open Termux (use a current Termux build from a trusted source) and install required packages:

```bash
pkg install -y python nodejs-lts rust clang make pkg-config libffi openssl unzip
termux-setup-storage
mkdir -p ~/argus-source
unzip -o ~/storage/downloads/ARGUS_OSINT.zip -d ~/argus-source
```

3. Change into the extracted repository root — the directory containing `install.sh` (the ZIP may add a repository-name subdirectory), then run:

```bash
cd ~/argus-source/<extracted-repository-directory>
bash install.sh
argus
```

Replace the placeholder directory with the actual folder shown by `ls ~/argus-source`; do not type the angle brackets.

Run the installer from the extracted repository root. It copies the project to `~/.argus`, builds the React frontend, installs Python dependencies in a virtual environment, and adds the `argus` command to Termux's executable path. It leaves local data and `.env` in place when updating an existing installation.

On a new empty database the installer enables a **local-only captive bootstrap account**: sign in as `argus@localhost` with initial password `argus`, then immediately set a new password when prompted. Do not expose this setup to other devices or the public Internet. The bootstrap is disabled for production Docker configuration.

Open this address in Android Chrome or another browser:

```text
http://127.0.0.1:8000
```

The first sign-in requires a password change. Registration is then closed because the administrator account already exists.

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
