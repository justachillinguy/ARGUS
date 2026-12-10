<#
.SYNOPSIS
  Build the ARGUS Windows desktop application and NSIS installer (ARGUS-Setup-x64.exe).
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$BackendDir = Join-Path $Root 'backend'
$FrontendDir = Join-Path $Root 'frontend'
$DesktopDir = Join-Path $Root 'desktop'
$TauriResBackend = Join-Path $DesktopDir 'src-tauri\resources\backend'

Write-Host "== 1/4 Building ARGUS React frontend =="
Push-Location $FrontendDir
try {
  npm run build
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

Write-Host "== 2/4 Packaging Python FastAPI backend with PyInstaller =="
Push-Location $BackendDir
try {
  $pyinstaller = Join-Path $BackendDir '.venv\Scripts\pyinstaller.exe'
  if (-not (Test-Path $pyinstaller)) {
    Write-Error "PyInstaller not found in backend\.venv. Install with: uv pip install --python backend\.venv\Scripts\python.exe pyinstaller"
    exit 1
  }
  & $pyinstaller --clean --noconfirm argus_backend.spec
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

Write-Host "== 3/4 Copying bundled backend into Tauri resources =="
if (Test-Path $TauriResBackend) {
  Remove-Item -Recurse -Force $TauriResBackend
}
New-Item -ItemType Directory -Force -Path $TauriResBackend | Out-Null
Copy-Item -Recurse -Force (Join-Path $BackendDir 'dist\argus-backend\*') $TauriResBackend

Write-Host "== 4/4 Building Tauri 2 Windows installer =="
Push-Location $DesktopDir
try {
  if (-not (Test-Path 'node_modules')) {
    npm install --no-audit --no-fund
  }
  npm run build
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

$nsisDir = Join-Path $DesktopDir 'src-tauri\target\release\bundle\nsis'
$exe = Get-ChildItem -Path $nsisDir -Filter '*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($exe) {
  $namedCopy = Join-Path $DesktopDir 'dist\ARGUS-Setup-x64.exe'
  New-Item -ItemType Directory -Force -Path (Join-Path $DesktopDir 'dist') | Out-Null
  Copy-Item -Force $exe.FullName $namedCopy
  Write-Host "`nWindows installer ready: $namedCopy" -ForegroundColor Green
} else {
  Write-Warning "Installer .exe not found under $nsisDir"
}
