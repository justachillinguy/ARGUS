# Smoke-test on a clean Windows x64 runner. Never reuse a real user's workspace.
[CmdletBinding()]
param([Parameter(Mandatory = $true)][string]$Installer)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or -not $env:RUNNER_TEMP) {
  throw 'This smoke test requires an isolated Windows Actions runner.'
}

$package = (Resolve-Path -LiteralPath $Installer).Path
$dir = Join-Path $env:RUNNER_TEMP ('argus-installed-' + [Guid]::NewGuid().ToString('N'))
$data = Join-Path $env:APPDATA 'org.argus.osint.desktop'
if (Test-Path -LiteralPath $data) { throw 'Refusing to use a pre-existing ARGUS workspace.' }
$install = Start-Process -FilePath $package -ArgumentList "/S /D=$dir" -PassThru
if (-not $install.WaitForExit(180000)) {
  $install.Kill()
  throw 'Silent installation timed out.'
}
if ($install.ExitCode -ne 0) { throw "Silent installation exited with $($install.ExitCode)." }

$shellExe = Join-Path $dir 'argus-desktop.exe'
$frozen = @(Get-ChildItem -LiteralPath $dir -Recurse -Filter 'argus-backend.exe' -File)
if (-not (Test-Path -LiteralPath $shellExe -PathType Leaf) -or $frozen.Count -ne 1) {
  throw 'The expected installed desktop shell and bundled backend were not found.'
}

# Start the application without any development Python/Rust/Node tools on PATH.
# Restore the Actions process environment immediately after spawning its child.
$previousPath = $env:Path
try {
  $env:Path = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem"
  $app = Start-Process -FilePath $shellExe -WorkingDirectory $dir -PassThru
} finally {
  $env:Path = $previousPath
}
$sidecar = $null
$api = $null
try {
  $deadline = (Get-Date).AddSeconds(90)
  while ((Get-Date) -lt $deadline) {
    $app.Refresh()
    if ($app.HasExited) { throw "Installed ARGUS exited before startup: $($app.ExitCode)." }
    $owned = @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $($app.Id)" |
      Where-Object { $_.ExecutablePath -eq $frozen[0].FullName })
    if ($owned.Count -gt 1) { throw 'More than one bundled backend was launched.' }
    if ($owned.Count -eq 1) {
      $sidecar = [int]$owned[0].ProcessId
      $listeners = @(Get-NetTCPConnection -OwningProcess $sidecar -State Listen -ErrorAction SilentlyContinue)
      if (@($listeners | Where-Object { $_.LocalAddress -ne '127.0.0.1' }).Count -gt 0) {
        throw 'Bundled backend exposed a listener outside IPv4 loopback.'
      }
      $log = Join-Path $data 'logs/backend.log'
      if ($listeners.Count -eq 1 -and (Test-Path -LiteralPath $log) -and
          (Select-String -LiteralPath $log -SimpleMatch 'Application startup complete.' -Quiet) -and
          (Test-Path -LiteralPath (Join-Path $data 'data/argus.db'))) {
        $api = "http://127.0.0.1:$($listeners[0].LocalPort)/api/health"
        break
      }
    }
    Start-Sleep -Milliseconds 500
  }
  if (-not $api) { throw 'Application did not launch a ready bundled backend with a local database.' }

  $guard = Invoke-WebRequest -Uri $api -TimeoutSec 5 -SkipHttpErrorCheck -NoProxy
  if ($guard.StatusCode -ne 403) { throw 'The installed loopback API did not reject an unkeyed request.' }
  $app.Refresh()
  if (-not $app.CloseMainWindow() -or -not $app.WaitForExit(30000) -or $app.ExitCode -ne 0) {
    throw 'The installed shell did not close normally.'
  }
  $deadline = (Get-Date).AddSeconds(10)
  while ((Get-Process -Id $sidecar -ErrorAction SilentlyContinue) -and (Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 100
  }
  if (Get-Process -Id $sidecar -ErrorAction SilentlyContinue) { throw 'The bundled backend survived normal app exit.' }

  if (-not $env:GITHUB_ENV) { throw 'Expected an isolated GitHub Actions environment file.' }
  "ARGUS_TEST_DESKTOP_EXE=$($frozen[0].FullName)" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8
  Write-Host 'Installed app launched its protected local backend and cleaned up on exit.'
} finally {
  $app.Refresh()
  if (-not $app.HasExited) { Stop-Process -Id $app.Id -ErrorAction SilentlyContinue }
  if ($sidecar) { Stop-Process -Id $sidecar -ErrorAction SilentlyContinue }
}
