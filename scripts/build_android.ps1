<#
.SYNOPSIS
  Build the ARGUS Android APK via Vite + Capacitor + Gradle.
#>
[CmdletBinding()]
param(
  [ValidateSet('debug', 'release')]
  [string]$Variant = 'debug',
  [switch]$Standalone
)

$ErrorActionPreference = 'Stop'
$gradleMode = @()
if ($Standalone) {
  if (-not $env:ARGUS_ANDROID_WHEELS -or -not (Test-Path -LiteralPath $env:ARGUS_ANDROID_WHEELS -PathType Container)) {
    throw 'Set ARGUS_ANDROID_WHEELS to a trusted Android wheelhouse. See docs/ANDROID_STANDALONE.md.'
  }
  $env:ARGUS_ANDROID_WHEELS = (Resolve-Path -LiteralPath $env:ARGUS_ANDROID_WHEELS).Path
  if ($env:ARGUS_ANDROID_PYTHON) {
    & $env:ARGUS_ANDROID_PYTHON -c 'import sys; assert sys.version_info[:2] == (3, 13)'
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  }
  $abis = if ($env:ARGUS_ANDROID_ABIS) { $env:ARGUS_ANDROID_ABIS } else { 'arm64-v8a' }
  $gradleMode = @('-PargusAndroidStandalone=true', "-PargusAndroidAbis=$abis")
}
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

if (-not $env:ANDROID_HOME -and (Test-Path 'C:\Android\android-sdk')) {
  $env:ANDROID_HOME = 'C:\Android\android-sdk'
}
if (-not (Get-Command javac -ErrorAction SilentlyContinue)) {
  Write-Error "JDK (javac) is required to build the Android APK."
  exit 1
}
$javacDir = Split-Path -Parent (Split-Path -Parent (Get-Command javac).Source)
$env:JAVA_HOME = $javacDir

Write-Host "== 1/3 Building ARGUS React frontend =="
Push-Location (Join-Path $Root 'frontend')
try {
  npm ci --no-audit --no-fund
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  npm run build
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

Write-Host "== 2/3 Syncing Capacitor Android assets =="
Push-Location (Join-Path $Root 'mobile')
try {
  if (-not (Test-Path 'node_modules')) {
    npm ci --no-audit --no-fund
  }
  npx cap sync android
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

Write-Host "== 3/3 Building Android APK ($Variant) =="
Push-Location (Join-Path $Root 'mobile\android')
try {
  $task = if ($Variant -eq 'release') { 'assembleRelease' } else { 'assembleDebug' }
  & .\gradlew.bat $task --no-daemon @gradleMode
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  Pop-Location
}

$apkRel = if ($Variant -eq 'release') {
  'mobile\android\app\build\outputs\apk\release\app-release-unsigned.apk'
} else {
  'mobile\android\app\build\outputs\apk\debug\app-debug.apk'
}
$apkPath = Join-Path $Root $apkRel
if (Test-Path $apkPath) {
  $mode = if ($Standalone) { 'standalone' } else { 'connected' }
  Write-Host "`n$mode APK generated: $apkPath" -ForegroundColor Green
} else {
  throw "Build finished without the expected APK: $apkPath"
}
