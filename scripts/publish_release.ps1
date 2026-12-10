<#
.SYNOPSIS
  Upload verified local Windows (.exe) and Android (.apk) release binaries plus SHA-256 checksums to GitHub Releases.
  Requires GitHub CLI (`gh`) authenticated for the repository (no GitHub Actions involved).
#>
[CmdletBinding()]
param(
  [string]$Version = '0.2.0',
  [string]$Target = 'main'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$WinExe = Join-Path $Root 'desktop\dist\ARGUS-Setup-x64.exe'
$AndroidApk = Join-Path $Root 'mobile\android\app\build\outputs\apk\debug\app-debug.apk'

if (-not (Test-Path $WinExe)) {
  Write-Error "Windows installer not found: $WinExe. Run scripts\build_windows.ps1 first."
  exit 1
}
if (-not (Test-Path $AndroidApk)) {
  Write-Error "Android APK not found: $AndroidApk. Run scripts\build_android.ps1 first."
  exit 1
}

$StageDir = Join-Path ([System.IO.Path]::GetTempPath()) ("argus-release-" + $Version)
if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

try {
  $WinAsset = Join-Path $StageDir 'ARGUS-Setup-x64.exe'
  $ApkAsset = Join-Path $StageDir "ARGUS-Android-v$Version-debug.apk"
  $SumsFile = Join-Path $StageDir 'SHA256SUMS.txt'

  Copy-Item -Force $WinExe $WinAsset
  Copy-Item -Force $AndroidApk $ApkAsset

  $hWin = (Get-FileHash -Algorithm SHA256 $WinAsset).Hash.ToLowerInvariant()
  $hApk = (Get-FileHash -Algorithm SHA256 $ApkAsset).Hash.ToLowerInvariant()
  @(
    "$hWin  ARGUS-Setup-x64.exe"
    "$hApk  ARGUS-Android-v$Version-debug.apk"
  ) | Set-Content -Path $SumsFile -Encoding ASCII

  $Tag = "v$Version"
  $Notes = @"
## ARGUS $Tag — Multi-Platform Release

### Downloads
- **Windows Desktop Installer (x64, unsigned):** ``ARGUS-Setup-x64.exe`` — Tauri 2 desktop app with bundled Python FastAPI backend (zero Python/Node installation required; stores local data in ``%APPDATA%\org.argus.osint.desktop\data``).
- **Android APK (debug-signed):** ``ARGUS-Android-v$Version-debug.apk`` — Capacitor 6 Android app connecting to a self-hosted ARGUS server or local Termux node.
- **Checksums:** Verify downloads with ``SHA256SUMS.txt``.

> Note: The Windows installer is unsigned (Windows SmartScreen may prompt for confirmation) and the Android APK is debug-signed (``CN=Android Debug``). Built locally via ``scripts/build_windows.ps1`` and ``scripts/build_android.ps1``.
"@

  $prevEap = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  gh release view $Tag *> $null
  $exists = ($LASTEXITCODE -eq 0)
  $ErrorActionPreference = $prevEap

  if ($exists) {
    gh release upload $Tag $WinAsset $ApkAsset $SumsFile --clobber
  } else {
    gh release create $Tag $WinAsset $ApkAsset $SumsFile --target $Target --title "ARGUS $Tag (Windows + Android)" --notes $Notes
  }
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Remove-Item -Recurse -Force $StageDir -ErrorAction SilentlyContinue
}
