<#
.SYNOPSIS
  Stage matching ARGUS artifacts and optionally create a NEW private GitHub draft pre-release.
  No stable promotion, tag creation, clobbering, or automatic publishing.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)][string]$Provenance,
  [Parameter(Mandatory)][string]$StageDir,
  [string]$WindowsExe,
  [string]$StandaloneApk,
  [string]$ConnectedApk,
  [string]$Aapt = 'aapt',
  [string]$Apksigner = 'apksigner',
  [string]$Python = 'python',
  [switch]$CreateDraft
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Repo = 'justachillinguy/ARGUS'
$Prepare = Join-Path $PSScriptRoot 'prepare_release.py'
$stageArgs = @($Prepare, 'stage', '--provenance', $Provenance, '--output', $StageDir, '--aapt', $Aapt, '--apksigner', $Apksigner)
if ($WindowsExe) { $stageArgs += @('--windows', $WindowsExe) }
if ($StandaloneApk) { $stageArgs += @('--standalone', $StandaloneApk) }
if ($ConnectedApk) { $stageArgs += @('--connected', $ConnectedApk) }
& $Python @stageArgs
if ($LASTEXITCODE -ne 0) { throw 'Release staging failed.' }
if (-not $CreateDraft) { return }

$BuildInfo = Get-Content -Raw -LiteralPath (Join-Path $StageDir 'BUILDINFO.json') | ConvertFrom-Json
$Tag = 'v' + $BuildInfo.version
$Remote = "https://github.com/$Repo.git"
$TagRef = "refs/tags/$Tag"
$refs = & git -C $Root ls-remote $Remote $TagRef ('{0}^{{}}' -f $TagRef)
if ($LASTEXITCODE -ne 0) { throw 'Cannot verify the remote tag.' }
$Resolved = $null
foreach ($line in $refs) {
  $fields = $line -split "\s+"
  if ($fields.Length -ne 2) { continue }
  if ($fields[1] -eq $TagRef -and -not $Resolved) { $Resolved = $fields[0] }
  if ($fields[1] -eq ('{0}^{{}}' -f $TagRef)) { $Resolved = $fields[0] }
}
if ($Resolved -ne $BuildInfo.git_commit) {
  throw "The pre-existing remote tag $Tag must resolve to the exact staged commit."
}

$Notes = @"
Preview build from commit $($BuildInfo.git_commit).

Consult BUILDINFO.json for each attached artifact's backend mode, signing and verification status. Verify downloads against SHA256SUMS.txt. Do not treat this draft as a production release.
"@
$files = @(Get-ChildItem -LiteralPath $StageDir -File | ForEach-Object { $_.FullName })
# gh refuses creation if a release for this tag already exists; never edit or overwrite it.
& gh release create $Tag @files --repo $Repo --verify-tag --draft --prerelease --latest=false --title "ARGUS $Tag — Standalone Intelligence Engine" --notes $Notes
if ($LASTEXITCODE -ne 0) { throw 'Draft creation failed; staging files were retained.' }
