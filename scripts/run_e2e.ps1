$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$BackendDir = Join-Path $Root 'backend'
$E2eDir = Join-Path $Root 'e2e'
$PyExe = Join-Path $BackendDir '.venv\Scripts\python.exe'
$TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("argus-e2e-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null

$Port = 18019
$DbPath = (Join-Path $TempDir 'argus_e2e.db') -replace '\\', '/'
$env:ARGUS_IGNORE_DOTENV = '1'
$env:ENVIRONMENT = 'development'
$env:SECRET_KEY = 'e2e-test-secret-key-with-sufficient-entropy-for-local-run'
$env:DATABASE_URL = "sqlite:///$DbPath"
$env:ARGUS_DATA_DIR = Join-Path $TempDir 'data'
$env:ARGUS_BOOTSTRAP_DEFAULT_ADMIN = 'false'
$env:ALLOW_PUBLIC_REGISTRATION = 'true'
$env:GUEST_ENABLED = 'true'
$env:TRUSTED_HOSTS = '127.0.0.1,localhost'
$env:CORS_ORIGINS = "http://127.0.0.1:$Port,http://localhost:$Port"

$proc = Start-Process -FilePath $PyExe `
  -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port") `
  -WorkingDirectory $BackendDir `
  -PassThru -WindowStyle Hidden

try {
  $ready = $false
  for ($i = 0; $i -lt 40; $i++) {
    try {
      $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2
      if ($resp.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
    Start-Sleep -Milliseconds 350
  }
  if (-not $ready) {
    throw "Backend E2E server did not become ready on port $Port"
  }
  $env:ARGUS_E2E_URL = "http://127.0.0.1:$Port"
  Push-Location $E2eDir
  try {
    npx playwright test
    exit $LASTEXITCODE
  } finally {
    Pop-Location
  }
} finally {
  if ($proc -and -not $proc.HasExited) {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
  }
  Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue
}
