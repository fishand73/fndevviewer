from __future__ import annotations

import tempfile
import unittest
import os
from pathlib import Path

from app.server.hardware import HardwareCollector, PciIdDatabase


def write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


class HardwareCollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.usb = self.root / "usb"
        self.pci = self.root / "pci"
        self.usb.mkdir()
        self.pci.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def collector(self) -> HardwareCollector:
        return HardwareCollector(self.usb, self.pci, PciIdDatabase(candidates=[]))

    def test_usb_topology_and_interfaces(self) -> None:
        for name, product, vendor, device_class in (
            ("usb1", "xHCI Host Controller", "1d6b", "09"),
            ("1-2", "USB Hub", "2109", "09"),
            ("1-2.3", "Backup SSD", "174c", "00"),
        ):
            base = self.usb / name
            write(base / "idVendor", vendor)
            write(base / "idProduct", "1234")
            write(base / "product", product)
            write(base / "bDeviceClass", device_class)
            write(base / "speed", "5000")
        if os.name != "nt":
            interface = self.usb / "1-2.3:1.0"
            write(interface / "bInterfaceClass", "08")
            write(interface / "bInterfaceSubClass", "06")
            write(interface / "bInterfaceProtocol", "62")
            write(interface / "interface", "Mass Storage")

        tree, warnings = self.collector().collect_usb()
        self.assertFalse(warnings)
        self.assertEqual(tree[0]["location"], "usb1")
        self.assertEqual(tree[0]["children"][0]["location"], "1-2")
        disk = tree[0]["children"][0]["children"][0]
        self.assertEqual(disk["product"], "Backup SSD")
        if os.name != "nt":
            self.assertEqual(disk["interfaces"][0]["className"], "大容量存储设备")

    @unittest.skipIf(os.name == "nt", "Windows 文件名不能包含 PCI BDF 所需的冒号")
    def test_pci_device_fields(self) -> None:
        device = self.pci / "0000:01:00.0"
        write(device / "vendor", "0x10de")
        write(device / "device", "0x1abc")
        write(device / "class", "0x030200")
        write(device / "revision", "0xa1")
        write(device / "current_link_speed", "8.0 GT/s PCIe")
        write(device / "current_link_width", "16")

        tree, warnings = self.collector().collect_pci()
        self.assertFalse(warnings)
        self.assertEqual(len(tree), 1)
        self.assertEqual(tree[0]["vendorName"], "NVIDIA")
        self.assertEqual(tree[0]["className"], "3D 控制器")
        self.assertEqual(tree[0]["currentLinkWidth"], "16")

    def test_missing_sysfs_returns_warning(self) -> None:
        collector = HardwareCollector(self.root / "missing-usb", self.root / "missing-pci")
        snapshot = collector.collect()
        self.assertEqual(snapshot["summary"]["usbDevices"], 0)
        self.assertEqual(snapshot["summary"]["pciDevices"], 0)
        self.assertEqual(len(snapshot["warnings"]), 2)


if __name__ == "__main__":
    unittest.main()
