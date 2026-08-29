param(
  [ValidateRange(0, 9999)]
  [int]$UpkBuild = 1
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

& (Join-Path $ProjectRoot "build.ps1")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& (Join-Path $ProjectRoot "build-upk.ps1") -Build $UpkBuild
exit $LASTEXITCODE
