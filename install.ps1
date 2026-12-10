<#
.SYNOPSIS
  ARGUS OSINT — Windows PowerShell one-command local installer.
.DESCRIPTION
  Checks Python and Node.js prerequisites, sets up backend/.venv, installs
  dependencies, builds the React frontend bundle, initializes local SQLite
  configuration, checks port 8000 availability, and prints the launch URL.
#>
[CmdletBinding()]
param(
  [switch]$NoStart,
  [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "`n  ARGUS OSINT — Windows Setup" -ForegroundColor Yellow
Write-Host "  Workspace: $Root`n"

# 1. Verify Python (>= 3.11)
$PythonCmd = $null
foreach ($candidate in @('py -3.12', 'py -3.11', 'python')) {
  try {
    $verOut = Invoke-Expression "$candidate --version 2>&1"
    if ($LASTEXITCODE -eq 0 -and $verOut -match 'Python 3\.(\d+)') {
      if ([int]$Matches[1] -ge 11) {
        $PythonCmd = $candidate
        Write-Host "  [OK] $verOut" -ForegroundColor Green
        break
      }
    }
  } catch { }
}
if (-not $PythonCmd) {
  Write-Error "Python 3.11 or newer is required. Install Python from https://www.python.org/downloads/ and re-run."
  exit 1
}

# 2. Verify Node.js & npm
foreach ($tool in @('node', 'npm')) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    Write-Error "Missing '$tool'. Install Node.js LTS (>= 20.19 or >= 22.12) from https://nodejs.org/ and re-run."
    exit 1
  }
}
Write-Host "  [OK] Node $(node --version) / npm $(npm --version)" -ForegroundColor Green

# 3. Create backend virtualenv & install dependencies
$VenvDir = Join-Path $Root "backend\.venv"
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
  Write-Host "`n  Creating Python virtual environment..."
  Invoke-Expression "$PythonCmd -m venv `"$VenvDir`""
}
Write-Host "  Installing backend dependencies..."
& $VenvPy -m pip install -r (Join-Path $Root "backend\requirements.txt") -q

# 4. Install frontend dependencies & build static bundle
Write-Host "  Installing frontend packages & building bundle..."
Push-Location (Join-Path $Root "frontend")
try {
  if (Test-Path "package-lock.json") {
    npm ci --no-audit --no-fund
  } else {
    npm install --no-audit --no-fund
  }
  npm run build
} finally {
  Pop-Location
}

# 5. Prepare local directories & backend/.env
$BackendData = Join-Path $Root "backend\data"
New-Item -ItemType Directory -Force -Path $BackendData, (Join-Path $Root "logs"), (Join-Path $Root "run") | Out-Null

$EnvFile = Join-Path $Root "backend\.env"
if (-not (Test-Path $EnvFile)) {
  $Secret = & $VenvPy -c "import secrets; print(secrets.token_hex(32))"
  @"
ENVIRONMENT=development
ARGUS_BOOTSTRAP_DEFAULT_ADMIN=true
ALLOW_PUBLIC_REGISTRATION=true
GUEST_ENABLED=true
GUEST_RETENTION_DAYS=7
SECRET_KEY=$Secret
DATABASE_URL=sqlite:///./data/argus.db
TRUSTED_HOSTS=127.0.0.1,localhost
CORS_ORIGINS=http://127.0.0.1:$Port,http://localhost:$Port
MAX_HTTP_RESPONSE_BYTES=2500000
"@ | Set-Content -Path $EnvFile -Encoding UTF8
  Write-Host "  [OK] Created local backend\.env (SQLite + loopback)" -ForegroundColor Green
} else {
  Write-Host "  [OK] Keeping existing backend\.env" -ForegroundColor Green
}

# 6. Check port availability
$portBusy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($portBusy) {
  Write-Warning "Port $Port is currently in use. Stop the existing process or set `$env:ARGUS_PORT before launching."
}

Write-Host "`n  Installation complete!" -ForegroundColor Green
if ($NoStart) {
  Write-Host "  Start ARGUS anytime with: python argus_cli.py start"
  Write-Host "  Then open: http://127.0.0.1:$Port`n"
} else {
  $env:ARGUS_PORT = "$Port"
  & $VenvPy (Join-Path $Root "argus_cli.py") start
}
