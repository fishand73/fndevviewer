param(
  [ValidateRange(0, 9999)]
  [int]$Build = 1,
  [string]$GoExe = "",
  [string]$UgcliExe = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = [IO.Path]::GetFullPath((Split-Path -Parent $MyInvocation.MyCommand.Path))
$UpkRoot = [IO.Path]::GetFullPath((Join-Path $ProjectRoot "ugreen"))
$BackendRoot = Join-Path $UpkRoot "backend"
$CommonRoot = Join-Path $UpkRoot "rootfs_common"
$WebRoot = Join-Path $CommonRoot "www"
$Amd64Bin = Join-Path $UpkRoot "rootfs_amd64\bin\hardware-tree-viewer"
$Arm64Bin = Join-Path $UpkRoot "rootfs_arm64\bin\hardware-tree-viewer"
$BuildCache = Join-Path $UpkRoot "build_cache"
$DistRoot = Join-Path $ProjectRoot "dist"

function Assert-UnderUpkRoot([string]$Path) {
  $Resolved = [IO.Path]::GetFullPath($Path)
  if (-not $Resolved.StartsWith($UpkRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "拒绝操作 UPK 工程目录以外的路径：$Resolved"
  }
  return $Resolved
}

function Resolve-Tool([string]$Explicit, [string]$Bundled, [string]$CommandName) {
  if ($Explicit) {
    $Resolved = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Explicit)
    if (-not (Test-Path -LiteralPath $Resolved -PathType Leaf)) { throw "未找到工具：$Resolved" }
    return $Resolved
  }
  if (Test-Path -LiteralPath $Bundled -PathType Leaf) { return $Bundled }
  $Command = Get-Command $CommandName -ErrorAction SilentlyContinue
  if ($Command) { return $Command.Source }
  throw "未找到 $CommandName。请安装该工具，或通过参数指定可执行文件。"
}

$Go = Resolve-Tool $GoExe (Join-Path $ProjectRoot "tools\go\bin\go.exe") "go"
$Ugcli = Resolve-Tool $UgcliExe (Join-Path $ProjectRoot "tools\ugcli-1.1.0.13-windows-amd64.exe") "ugcli"

foreach ($Path in @($WebRoot, (Split-Path -Parent $Amd64Bin), (Split-Path -Parent $Arm64Bin), $BuildCache)) {
  $SafePath = Assert-UnderUpkRoot $Path
  if (Test-Path -LiteralPath $SafePath) { Remove-Item -LiteralPath $SafePath -Recurse -Force }
  New-Item -ItemType Directory -Path $SafePath -Force | Out-Null
}

Copy-Item -LiteralPath (Join-Path $ProjectRoot "app\web\styles.css") -Destination (Join-Path $WebRoot "styles.css")
Copy-Item -LiteralPath (Join-Path $ProjectRoot "app\web\app.js") -Destination (Join-Path $WebRoot "app.js")
Copy-Item -LiteralPath (Join-Path $ProjectRoot "ICON_256.PNG") -Destination (Join-Path $CommonRoot "icon.png") -Force
Copy-Item -LiteralPath (Join-Path $ProjectRoot "ICON_256.PNG") -Destination (Join-Path $WebRoot "icon.png") -Force

$IndexSource = [IO.File]::ReadAllText((Join-Path $ProjectRoot "app\web\index.html"), [Text.Encoding]::UTF8)
$IndexSource = $IndexSource.Replace('<html lang="zh-CN">', '<html lang="zh-CN" data-app-base="">')
$IndexSource = $IndexSource.Replace('href="/app/fndevviewer/styles.css?v=1.0.4"', 'href="./styles.css?v=1.0.4"')
$IndexSource = $IndexSource.Replace('src="/app/fndevviewer/app.js?v=1.0.4"', 'src="./app.js?v=1.0.4"')
$IndexSource = $IndexSource.Replace('FN DEVICE VIEWER', 'HARDWARE TREE VIEWER')
$IndexSource = $IndexSource.Replace('FN Device Viewer 1.0.4', 'Hardware Tree Viewer 1.0.4')
[IO.File]::WriteAllText((Join-Path $WebRoot "index.html"), $IndexSource, [Text.UTF8Encoding]::new($false))

$PreviousEnvironment = @{
  CGO_ENABLED = $env:CGO_ENABLED
  GOOS = $env:GOOS
  GOARCH = $env:GOARCH
  GOCACHE = $env:GOCACHE
  GOMODCACHE = $env:GOMODCACHE
}
try {
  $env:CGO_ENABLED = "0"
  $env:GOOS = "linux"
  $env:GOCACHE = Join-Path $BuildCache "go-build"
  $env:GOMODCACHE = Join-Path $BuildCache "go-mod"
  foreach ($Target in @(
    @{ Arch = "amd64"; Output = $Amd64Bin },
    @{ Arch = "arm64"; Output = $Arm64Bin }
  )) {
    $env:GOARCH = $Target.Arch
    Push-Location $BackendRoot
    try {
      & $Go build -trimpath -ldflags "-s -w -buildid=" -o $Target.Output .
      if ($LASTEXITCODE -ne 0) { throw "Go $($Target.Arch) 后端编译失败。" }
    } finally {
      Pop-Location
    }
  }
} finally {
  foreach ($Name in $PreviousEnvironment.Keys) {
    if ($null -eq $PreviousEnvironment[$Name]) {
      Remove-Item -Path "Env:$Name" -ErrorAction SilentlyContinue
    } else {
      Set-Item -Path "Env:$Name" -Value $PreviousEnvironment[$Name]
    }
  }
}

Push-Location $UpkRoot
try {
  & $Ugcli check
  if ($LASTEXITCODE -ne 0) { throw "ugcli check 校验失败。" }
  & $Ugcli pack --arch all --build $Build
  if ($LASTEXITCODE -ne 0) { throw "ugcli pack 打包失败。" }
} finally {
  Pop-Location
}

$OfficialOutput = Join-Path $UpkRoot "build_dir\pkgs\upk"
$Packages = @(Get-ChildItem -LiteralPath $OfficialOutput -Filter "*.upk" -File)
if ($Packages.Count -ne 2) { throw "预期生成 2 个 UPK，实际为 $($Packages.Count)：$OfficialOutput" }
New-Item -ItemType Directory -Path $DistRoot -Force | Out-Null
foreach ($Package in $Packages) {
  $Destination = Join-Path $DistRoot $Package.Name
  Copy-Item -LiteralPath $Package.FullName -Destination $Destination -Force
  $Hash = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash.ToLowerInvariant()
  [IO.File]::WriteAllText("$Destination.sha256", "$Hash  $($Package.Name)`n", [Text.Encoding]::ASCII)
  Write-Output "已生成：$Destination"
  Write-Output "SHA-256：$Hash"
}
