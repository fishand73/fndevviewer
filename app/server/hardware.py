"""Read USB and PCI/PCIe topology directly from Linux sysfs.

The collector intentionally uses only the Python standard library and read-only
kernel interfaces.  It works when pciutils/usbutils are not installed and can
run as the unprivileged fnOS package user.
"""

from __future__ import annotations

import os
import platform
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


PCI_BDF_RE = re.compile(r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]$")
USB_DEVICE_RE = re.compile(r"^(?P<bus>\d+)-(?P<ports>\d+(?:\.\d+)*)$")
USB_ROOT_RE = re.compile(r"^usb(?P<bus>\d+)$")

PCI_BASE_CLASSES = {
    0x00: "未分类设备",
    0x01: "存储控制器",
    0x02: "网络控制器",
    0x03: "显示控制器",
    0x04: "多媒体控制器",
    0x05: "内存控制器",
    0x06: "桥接设备",
    0x07: "通信控制器",
    0x08: "系统外设",
    0x09: "输入设备控制器",
    0x0A: "扩展坞",
    0x0B: "处理器",
    0x0C: "串行总线控制器",
    0x0D: "无线控制器",
    0x0E: "智能 I/O 控制器",
    0x0F: "卫星通信控制器",
    0x10: "加密控制器",
    0x11: "信号处理控制器",
    0x12: "处理加速器",
    0x13: "非关键仪表设备",
    0x40: "协处理器",
}

PCI_SUBCLASSES = {
    0x0100: "SCSI 存储控制器",
    0x0101: "IDE 控制器",
    0x0104: "RAID 总线控制器",
    0x0106: "SATA 控制器",
    0x0107: "SAS 控制器",
    0x0108: "NVMe 控制器",
    0x0200: "以太网控制器",
    0x0280: "其他网络控制器",
    0x0300: "VGA 兼容控制器",
    0x0302: "3D 控制器",
    0x0401: "多媒体音频控制器",
    0x0403: "高清音频控制器",
    0x0600: "主机桥",
    0x0601: "ISA 桥",
    0x0604: "PCI/PCIe 桥",
    0x0609: "半透明 PCI 桥",
    0x0780: "其他通信控制器",
    0x0805: "SD 主机控制器",
    0x0C03: "USB 控制器",
    0x0C05: "SMBus 控制器",
    0x0C80: "其他串行总线控制器",
}

USB_CLASSES = {
    0x00: "由接口定义",
    0x01: "音频设备",
    0x02: "通信设备",
    0x03: "人机接口设备",
    0x05: "物理设备",
    0x06: "图像设备",
    0x07: "打印设备",
    0x08: "大容量存储设备",
    0x09: "USB 集线器",
    0x0A: "CDC 数据设备",
    0x0B: "智能卡",
    0x0D: "内容安全设备",
    0x0E: "视频设备",
    0x0F: "个人健康设备",
    0x10: "音视频设备",
    0x11: "Billboard 设备",
    0xDC: "诊断设备",
    0xE0: "无线控制器",
    0xEF: "复合设备",
    0xFE: "应用特定设备",
    0xFF: "厂商自定义设备",
}

COMMON_PCI_VENDORS = {
    "1000": "Broadcom / LSI",
    "1022": "AMD",
    "10de": "NVIDIA",
    "10ec": "Realtek",
    "1234": "QEMU",
    "144d": "Samsung",
    "14e4": "Broadcom",
    "15b3": "Mellanox / NVIDIA",
    "17aa": "Lenovo",
    "1af4": "Red Hat / Virtio",
    "1b21": "ASMedia",
    "1d6a": "Aquantia / Marvell",
    "1e0f": "Amazon",
    "1f0a": "Netac",
    "8086": "Intel",
}


def _read(path: Path, default: str = "") -> str:
    try:
        value = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return default
    value = value.strip().replace("\x00", "")
    return "".join(ch for ch in value[:4096] if ch == "\t" or ord(ch) >= 32)


def _read_link_name(path: Path) -> str:
    try:
        return Path(os.path.realpath(path)).name if path.exists() else ""
    except OSError:
        return ""


def _hex_value(value: str, width: int = 4) -> str:
    cleaned = value.lower().removeprefix("0x")
    try:
        return f"{int(cleaned, 16):0{width}x}"
    except ValueError:
        return cleaned


def _int_value(value: str, base: int = 10, default: int = -1) -> int:
    try:
        return int(value, base)
    except (TypeError, ValueError):
        return default


def _natural_key(value: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", value)]


def _class_name(class_value: str) -> str:
    raw = class_value.lower().removeprefix("0x").zfill(6)
    code = _int_value(raw, 16, 0)
    base = (code >> 16) & 0xFF
    subclass = (code >> 8) & 0xFF
    return PCI_SUBCLASSES.get((base << 8) | subclass, PCI_BASE_CLASSES.get(base, "未知 PCI 设备"))


def _usb_class_name(value: str) -> str:
    return USB_CLASSES.get(_int_value(value, 16, -1), "未知 USB 设备")


def _treeify(nodes: dict[str, dict[str, Any]], parents: dict[str, str | None]) -> list[dict[str, Any]]:
    roots: list[dict[str, Any]] = []
    for node in nodes.values():
        node["children"] = []
    for node_id, node in nodes.items():
        parent_id = parents.get(node_id)
        if parent_id and parent_id in nodes and parent_id != node_id:
            nodes[parent_id]["children"].append(node)
        else:
            roots.append(node)

    def sort_branch(items: list[dict[str, Any]]) -> None:
        items.sort(key=lambda item: _natural_key(str(item.get("location", item.get("id", "")))))
        for item in items:
            sort_branch(item["children"])

    sort_branch(roots)
    return roots


class PciIdDatabase:
    """Small, optional pci.ids reader. Missing databases are harmless."""

    CANDIDATES = (
        "/usr/share/hwdata/pci.ids",
        "/usr/share/misc/pci.ids",
        "/usr/share/pci.ids",
    )

    def __init__(self, candidates: Iterable[str] | None = None) -> None:
        self.vendors: dict[str, str] = dict(COMMON_PCI_VENDORS)
        self.devices: dict[tuple[str, str], str] = {}
        for candidate in candidates or self.CANDIDATES:
            if self._load(Path(candidate)):
                break

    def _load(self, path: Path) -> bool:
        if not path.is_file():
            return False
        current_vendor = ""
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if not line.strip() or line.startswith("#") or line.startswith("C "):
                        continue
                    if not line.startswith("\t") and len(line) > 6:
                        vendor = line[:4].lower()
                        if re.fullmatch(r"[0-9a-f]{4}", vendor):
                            current_vendor = vendor
                            self.vendors[vendor] = line[6:].strip()
                    elif line.startswith("\t") and not line.startswith("\t\t") and current_vendor:
                        stripped = line.strip()
                        if len(stripped) > 6:
                            device = stripped[:4].lower()
                            if re.fullmatch(r"[0-9a-f]{4}", device):
                                self.devices[(current_vendor, device)] = stripped[6:].strip()
        except OSError:
            return False
        return True

    def vendor(self, vendor_id: str) -> str:
        return self.vendors.get(vendor_id.lower(), "")

    def device(self, vendor_id: str, device_id: str) -> str:
        return self.devices.get((vendor_id.lower(), device_id.lower()), "")


class HardwareCollector:
    def __init__(
        self,
        usb_root: str | Path = "/sys/bus/usb/devices",
        pci_root: str | Path = "/sys/bus/pci/devices",
        pci_database: PciIdDatabase | None = None,
    ) -> None:
        self.usb_root = Path(usb_root)
        self.pci_root = Path(pci_root)
        self.pci_database = pci_database or PciIdDatabase()

    def collect(self) -> dict[str, Any]:
        usb, usb_warnings = self.collect_usb()
        pci, pci_warnings = self.collect_pci()
        usb_flat = list(_walk(usb))
        pci_flat = list(_walk(pci))
        return {
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "system": self._system_info(),
            "summary": {
                "usbDevices": sum(1 for node in usb_flat if node.get("nodeType") == "device"),
                "usbBuses": sum(1 for node in usb_flat if node.get("nodeType") == "root-hub"),
                "pciDevices": len(pci_flat),
                "pciBridges": sum(1 for node in pci_flat if node.get("classCode", "").startswith("0604")),
                "drivers": len({node.get("driver") for node in usb_flat + pci_flat if node.get("driver")}),
            },
            "usb": usb,
            "pci": pci,
            "warnings": usb_warnings + pci_warnings,
        }

    def _system_info(self) -> dict[str, Any]:
        kernel = platform.release()
        try:
            hostname = socket.gethostname()
        except OSError:
            hostname = "fnOS"
        return {
            "hostname": hostname,
            "architecture": platform.machine() or "unknown",
            "kernel": kernel,
            "cpuCount": os.cpu_count() or 0,
        }

    def collect_usb(self) -> tuple[list[dict[str, Any]], list[str]]:
        warnings: list[str] = []
        if not self.usb_root.is_dir():
            return [], ["未找到 USB sysfs；当前系统可能未挂载 /sys 或没有 USB 总线。"]

        nodes: dict[str, dict[str, Any]] = {}
        parents: dict[str, str | None] = {}
        try:
            entries = sorted(self.usb_root.iterdir(), key=lambda path: _natural_key(path.name))
        except OSError as exc:
            return [], [f"无法读取 USB sysfs：{exc}"]

        for entry in entries:
            name = entry.name
            root_match = USB_ROOT_RE.match(name)
            device_match = USB_DEVICE_RE.match(name)
            if not root_match and not device_match:
                continue
            if not (entry / "idVendor").exists() and not root_match:
                continue

            vendor_id = _hex_value(_read(entry / "idVendor"))
            product_id = _hex_value(_read(entry / "idProduct"))
            product = _read(entry / "product")
            manufacturer = _read(entry / "manufacturer")
            device_class = _hex_value(_read(entry / "bDeviceClass"), 2)
            node_type = "root-hub" if root_match else "device"
            if not product:
                product = "USB 根集线器" if root_match else f"USB 设备 {vendor_id}:{product_id}"

            interfaces = self._usb_interfaces(name)
            node: dict[str, Any] = {
                "id": f"usb:{name}",
                "location": name,
                "nodeType": node_type,
                "label": product,
                "subtitle": manufacturer or _usb_class_name(device_class),
                "vendorId": vendor_id,
                "productId": product_id,
                "manufacturer": manufacturer,
                "product": product,
                "serial": _read(entry / "serial"),
                "deviceClass": device_class,
                "className": _usb_class_name(device_class),
                "deviceSubclass": _hex_value(_read(entry / "bDeviceSubClass"), 2),
                "deviceProtocol": _hex_value(_read(entry / "bDeviceProtocol"), 2),
                "usbVersion": _read(entry / "version"),
                "speed": _read(entry / "speed"),
                "busNumber": _read(entry / "busnum"),
                "deviceNumber": _read(entry / "devnum"),
                "maxPower": _read(entry / "bMaxPower"),
                "authorized": _read(entry / "authorized"),
                "removable": _read(entry / "removable"),
                "driver": _read_link_name(entry / "driver"),
                "interfaces": interfaces,
                "sysfsPath": str(entry.resolve()),
            }
            nodes[name] = node

            if root_match:
                parents[name] = None
            else:
                assert device_match is not None
                ports = device_match.group("ports")
                if "." in ports:
                    parent_name = f"{device_match.group('bus')}-{ports.rsplit('.', 1)[0]}"
                else:
                    parent_name = f"usb{device_match.group('bus')}"
                parents[name] = parent_name

        if not nodes:
            warnings.append("没有检测到 USB 设备。")
        return _treeify(nodes, parents), warnings

    def _usb_interfaces(self, device_name: str) -> list[dict[str, str]]:
        result: list[dict[str, str]] = []
        try:
            entries = sorted(self.usb_root.glob(f"{device_name}:*"), key=lambda path: _natural_key(path.name))
        except OSError:
            return result
        for interface in entries:
            class_code = _hex_value(_read(interface / "bInterfaceClass"), 2)
            result.append(
                {
                    "location": interface.name,
                    "number": _read(interface / "bInterfaceNumber"),
                    "alternateSetting": _read(interface / "bAlternateSetting"),
                    "classCode": class_code,
                    "className": _usb_class_name(class_code),
                    "subclass": _hex_value(_read(interface / "bInterfaceSubClass"), 2),
                    "protocol": _hex_value(_read(interface / "bInterfaceProtocol"), 2),
                    "name": _read(interface / "interface"),
                    "driver": _read_link_name(interface / "driver"),
                }
            )
        return result

    def collect_pci(self) -> tuple[list[dict[str, Any]], list[str]]:
        warnings: list[str] = []
        if not self.pci_root.is_dir():
            return [], ["未找到 PCI sysfs；当前系统可能未挂载 /sys 或平台没有 PCI 总线。"]

        nodes: dict[str, dict[str, Any]] = {}
        parents: dict[str, str | None] = {}
        try:
            entries = sorted(self.pci_root.iterdir(), key=lambda path: _natural_key(path.name))
        except OSError as exc:
            return [], [f"无法读取 PCI sysfs：{exc}"]

        known_bdfs = {entry.name for entry in entries if PCI_BDF_RE.match(entry.name)}
        for entry in entries:
            bdf = entry.name
            if bdf not in known_bdfs:
                continue
            vendor_id = _hex_value(_read(entry / "vendor"))
            device_id = _hex_value(_read(entry / "device"))
            class_code = _hex_value(_read(entry / "class"), 6)
            vendor_name = self.pci_database.vendor(vendor_id)
            device_name = self.pci_database.device(vendor_id, device_id)
            class_name = _class_name(class_code)
            label = device_name or class_name
            subtitle_parts = [part for part in (vendor_name, f"{vendor_id}:{device_id}") if part]

            numa_value = _read(entry / "numa_node")
            iommu_group = _read_link_name(entry / "iommu_group")
            node = {
                "id": f"pci:{bdf}",
                "location": bdf,
                "nodeType": "bridge" if class_code.startswith("0604") else "device",
                "label": label,
                "subtitle": " · ".join(subtitle_parts),
                "vendorId": vendor_id,
                "deviceId": device_id,
                "vendorName": vendor_name,
                "deviceName": device_name,
                "classCode": class_code,
                "className": class_name,
                "revision": _hex_value(_read(entry / "revision"), 2),
                "subsystemVendorId": _hex_value(_read(entry / "subsystem_vendor")),
                "subsystemDeviceId": _hex_value(_read(entry / "subsystem_device")),
                "driver": _read_link_name(entry / "driver"),
                "driverOverride": _read(entry / "driver_override"),
                "irq": _read(entry / "irq"),
                "numaNode": numa_value if numa_value != "-1" else "",
                "iommuGroup": iommu_group,
                "currentLinkSpeed": _read(entry / "current_link_speed"),
                "currentLinkWidth": _read(entry / "current_link_width"),
                "maxLinkSpeed": _read(entry / "max_link_speed"),
                "maxLinkWidth": _read(entry / "max_link_width"),
                "powerState": _read(entry / "power_state"),
                "modalias": _read(entry / "modalias"),
                "sysfsPath": str(entry.resolve()),
            }
            nodes[bdf] = node
            parents[bdf] = self._pci_parent(entry, bdf, known_bdfs)

        if not nodes:
            warnings.append("没有检测到 PCI/PCIe 设备。")
        return _treeify(nodes, parents), warnings

    @staticmethod
    def _pci_parent(entry: Path, bdf: str, known_bdfs: set[str]) -> str | None:
        try:
            parts = entry.resolve().parts
        except OSError:
            return None
        seen_current = False
        for part in reversed(parts):
            if part == bdf and not seen_current:
                seen_current = True
                continue
            if seen_current and part in known_bdfs:
                return part
        return None


def _walk(nodes: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for node in nodes:
        yield node
        yield from _walk(node.get("children", []))
