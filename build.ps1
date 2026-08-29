param(
  [string]$Output = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildScript = Join-Path $ProjectRoot "scripts\build_fpk.py"
$ValidateScript = Join-Path $ProjectRoot "scripts\validate_fpk.py"
$Fnpack = Join-Path $ProjectRoot "tools\fnpack-1.2.3-windows-amd64.exe"
$ManifestVersion = (Select-String -Path (Join-Path $ProjectRoot "manifest") -Pattern '^version=(.+)$').Matches.Groups[1].Value
$DefaultOutput = Join-Path $ProjectRoot "dist\fndevviewer-$ManifestVersion.fpk"
$FpkOutput = if ($Output) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output) } else { $DefaultOutput }

$AppRoot = [IO.Path]::GetFullPath((Join-Path $ProjectRoot "app"))
Get-ChildItem -LiteralPath $AppRoot -Directory -Recurse -Filter "__pycache__" | ForEach-Object {
  $CachePath = [IO.Path]::GetFullPath($_.FullName)
  if (-not $CachePath.StartsWith($AppRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "拒绝清理应用目录以外的缓存：$CachePath"
  }
  Remove-Item -LiteralPath $CachePath -Recurse -Force
}

if (Test-Path -LiteralPath $Fnpack) {
  Push-Location $ProjectRoot
  try {
    & $Fnpack build --directory $ProjectRoot
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  } finally {
    Pop-Location
  }
  $OfficialOutput = Join-Path $ProjectRoot "fndevviewer.fpk"
  if (-not (Test-Path -LiteralPath $OfficialOutput)) { throw "fnpack 未生成预期文件：$OfficialOutput" }
  $OutputDirectory = Split-Path -Parent $FpkOutput
  New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
  Move-Item -LiteralPath $OfficialOutput -Destination $FpkOutput -Force
  $Hash = (Get-FileHash -LiteralPath $FpkOutput -Algorithm SHA256).Hash.ToLowerInvariant()
  [IO.File]::WriteAllText("$FpkOutput.sha256", "$Hash  $([IO.Path]::GetFileName($FpkOutput))`n", [Text.Encoding]::ASCII)
  Write-Output "已使用飞牛官方 fnpack 1.2.3 生成：$FpkOutput"
} else {
  Write-Warning "未找到官方 fnpack，使用兼容打包器。"
  python $BuildScript --output $FpkOutput
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

python $ValidateScript $FpkOutput
exit $LASTEXITCODE
