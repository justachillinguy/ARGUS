<#
.SYNOPSIS
  Build the ARGUS Windows desktop application and NSIS installer (ARGUS-Setup-x64.exe).
#>
[CmdletBinding()]
param([string]$PyInstallerPath)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$env:VITE_APP_VERSION = (Get-Content -Raw -LiteralPath (Join-Path $Root 'VERSION')).Trim()
$env:VITE_BUILD_COMMIT = (& git -C $Root rev-parse --verify HEAD)
if ($LASTEXITCODE -ne 0) { throw 'Cannot identify the build commit.' }

$BackendDir = Join-Path $Root 'backend'
$FrontendDir = Join-Path $Root 'frontend'
$DesktopDir = Join-Path $Root 'desktop'
$TauriResBackend = Join-Path $DesktopDir 'src-tauri\resources\backend'

Write-Host "== 1/4 Building ARGUS React frontend =="
Push-Location $FrontendDir
try {
  npm ci --no-audit --no-fund
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  npm run build
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

Write-Host "== 2/4 Packaging Python FastAPI backend with PyInstaller =="
Push-Location $BackendDir
try {
  $pyinstaller = if ($PyInstallerPath) { (Resolve-Path -LiteralPath $PyInstallerPath).Path } else { Join-Path $BackendDir '.venv\Scripts\pyinstaller.exe' }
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
  npm ci --no-audit --no-fund
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  $nsisDir = Join-Path $DesktopDir 'src-tauri\target\release\bundle\nsis'
  if (Test-Path -LiteralPath $nsisDir) { Remove-Item -LiteralPath $nsisDir -Recurse -Force }
  npm run build
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

$nsisDir = Join-Path $DesktopDir 'src-tauri\target\release\bundle\nsis'
$executables = @(Get-ChildItem -LiteralPath $nsisDir -Filter '*x64-setup.exe' -File -ErrorAction SilentlyContinue)
if ($executables.Count -eq 1) {
  $exe = $executables[0]
  $namedCopy = Join-Path $DesktopDir 'dist\ARGUS-Windows-x64-Setup.exe'
  New-Item -ItemType Directory -Force -Path (Join-Path $DesktopDir 'dist') | Out-Null
  Copy-Item -Force $exe.FullName $namedCopy
  Write-Host "`nWindows installer ready: $namedCopy" -ForegroundColor Green
} else {
  throw "Expected one new x64 NSIS installer beneath $nsisDir"
}
