# 硬件树查看器（fnOS / UGOS Pro）

一个面向飞牛 fnOS 和绿联 UGOS Pro 的只读硬件拓扑查看器。应用直接读取 Linux `sysfs`，不依赖 `lspci`、`lsusb` 或 Docker，可在 x86_64 与 ARM64 NAS 上使用。

## 功能

- 按真实端口层级显示 USB 根集线器、Hub 和设备
- 按 PCI/PCIe 桥接路径显示控制器和终端设备
- 查看厂商/设备 ID、设备类别、内核驱动、USB 接口、PCIe 链路、IOMMU、NUMA 等信息
- 搜索、全部展开/收起、刷新及 JSON 快照导出
- 使用 fnOS 统一网关，沿用 NAS 登录态，并仅允许管理员访问
- 后台服务以独立应用用户运行，无 root 权限，无用户目录权限

## 构建 FPK

Windows PowerShell：

```powershell
.\build.ps1
```

或直接使用 Python 3.10+：

```bash
python scripts/build_fpk.py
python scripts/validate_fpk.py dist/fndevviewer-1.0.4.fpk
```

生成文件位于 `dist/fndevviewer-1.0.4.fpk`，旁边的 `.sha256` 文件用于校验下载或传输完整性。仓库内附飞牛官方 fnpack 1.2.3 Windows 打包器；`build.ps1` 优先使用官方工具，并校验 `app.tgz` 的 MD5、归档路径、JSON、图标尺寸和必需文件。没有官方工具时，Python 脚本可生成相同容器结构的兼容包。

## 构建 UPK

绿联版使用 UGOS Pro 原生 Go 后端，不依赖设备上的 Python。Windows PowerShell：

```powershell
.\build-upk.ps1
```

脚本使用官方 `ugcli` 执行工程检查并同时生成 AMD64、ARM64 安装包，产物位于 `dist`。如系统未安装 Go，可将官方 Windows Go 工具链解压到 `tools/go`；也可以分别用 `-GoExe`、`-UgcliExe` 指定工具路径。构建号可用 `-Build 2` 调整。

同时构建 FPK 和两个架构的 UPK：

```powershell
.\build-all.ps1
```

## 安装

### fnOS

1. 在 fnOS 应用中心选择“手动安装”。
2. 上传 `dist/fndevviewer-1.0.4.fpk` 并确认覆盖升级。
3. 系统会自动安装依赖 `python312`。
4. 从桌面打开“硬件树查看器”。该入口仅对管理员显示。

也可以在 fnOS 设备上执行：

```bash
appcenter-cli install-fpk fndevviewer-1.0.4.fpk
```

### UGOS Pro

1. 确认系统版本为 1.13.0.0000 或更高，并已取得绿联应用开发测试授权。
2. 根据 NAS CPU 架构选择 `amd64_...upk` 或 `arm64_...upk`。
3. 在应用中心选择“手动安装”，上传 UPK 后从桌面打开“硬件树查看器”。应用仅对管理员开放。

绿联版只声明系统默认提供的只读 `/sys` 访问，不申请系统命令、互联网或用户文件权限。

## 本地开发

```bash
python app/server/server.py --dev --port 8765
```

打开 `http://127.0.0.1:8765/app/fndevviewer`。非 Linux 开发机没有 `/sys`，界面会显示相应提示；采集器测试使用临时 sysfs 数据，不要求 Linux。

## 测试

```bash
python -m unittest discover -s tests -v
python -m compileall -q app scripts tests
```

运行日志位于 fnOS 的应用数据目录 `server.log`。应用只读取 `/sys/bus/usb/devices` 与 `/sys/bus/pci/devices`，不会执行硬件写操作。
