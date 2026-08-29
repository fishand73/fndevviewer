package main

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"time"
)

var (
	pciBDFPattern    = regexp.MustCompile(`^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]$`)
	usbDevicePattern = regexp.MustCompile(`^(\d+)-(\d+(?:\.\d+)*)$`)
	usbRootPattern   = regexp.MustCompile(`^usb(\d+)$`)
)

var pciBaseClasses = map[int]string{
	0x00: "未分类设备", 0x01: "存储控制器", 0x02: "网络控制器", 0x03: "显示控制器",
	0x04: "多媒体控制器", 0x05: "内存控制器", 0x06: "桥接设备", 0x07: "通信控制器",
	0x08: "系统外设", 0x09: "输入设备控制器", 0x0a: "扩展坞", 0x0b: "处理器",
	0x0c: "串行总线控制器", 0x0d: "无线控制器", 0x0e: "智能 I/O 控制器",
	0x0f: "卫星通信控制器", 0x10: "加密控制器", 0x11: "信号处理控制器",
	0x12: "处理加速器", 0x13: "非关键仪表设备", 0x40: "协处理器",
}

var pciSubclasses = map[int]string{
	0x0100: "SCSI 存储控制器", 0x0101: "IDE 控制器", 0x0104: "RAID 总线控制器",
	0x0106: "SATA 控制器", 0x0107: "SAS 控制器", 0x0108: "NVMe 控制器",
	0x0200: "以太网控制器", 0x0280: "其他网络控制器", 0x0300: "VGA 兼容控制器",
	0x0302: "3D 控制器", 0x0401: "多媒体音频控制器", 0x0403: "高清音频控制器",
	0x0600: "主机桥", 0x0601: "ISA 桥", 0x0604: "PCI/PCIe 桥", 0x0609: "半透明 PCI 桥",
	0x0780: "其他通信控制器", 0x0805: "SD 主机控制器", 0x0c03: "USB 控制器",
	0x0c05: "SMBus 控制器", 0x0c80: "其他串行总线控制器",
}

var usbClasses = map[int]string{
	0x00: "由接口定义", 0x01: "音频设备", 0x02: "通信设备", 0x03: "人机接口设备",
	0x05: "物理设备", 0x06: "图像设备", 0x07: "打印设备", 0x08: "大容量存储设备",
	0x09: "USB 集线器", 0x0a: "CDC 数据设备", 0x0b: "智能卡", 0x0d: "内容安全设备",
	0x0e: "视频设备", 0x0f: "个人健康设备", 0x10: "音视频设备", 0x11: "Billboard 设备",
	0xdc: "诊断设备", 0xe0: "无线控制器", 0xef: "复合设备", 0xfe: "应用特定设备",
	0xff: "厂商自定义设备",
}

var commonPCIVendors = map[string]string{
	"1000": "Broadcom / LSI", "1022": "AMD", "10de": "NVIDIA", "10ec": "Realtek",
	"1234": "QEMU", "144d": "Samsung", "14e4": "Broadcom", "15b3": "Mellanox / NVIDIA",
	"17aa": "Lenovo", "1af4": "Red Hat / Virtio", "1b21": "ASMedia",
	"1d6a": "Aquantia / Marvell", "1e0f": "Amazon", "1f0a": "Netac", "8086": "Intel",
}

type Interface struct {
	Location         string `json:"location"`
	Number           string `json:"number"`
	AlternateSetting string `json:"alternateSetting"`
	ClassCode        string `json:"classCode"`
	ClassName        string `json:"className"`
	Subclass         string `json:"subclass"`
	Protocol         string `json:"protocol"`
	Name             string `json:"name"`
	Driver           string `json:"driver"`
}

type Node struct {
	ID                string      `json:"id"`
	Location          string      `json:"location"`
	NodeType          string      `json:"nodeType"`
	Label             string      `json:"label"`
	Subtitle          string      `json:"subtitle"`
	VendorID          string      `json:"vendorId"`
	ProductID         string      `json:"productId,omitempty"`
	DeviceID          string      `json:"deviceId,omitempty"`
	VendorName        string      `json:"vendorName,omitempty"`
	DeviceName        string      `json:"deviceName,omitempty"`
	Manufacturer      string      `json:"manufacturer,omitempty"`
	Product           string      `json:"product,omitempty"`
	Serial            string      `json:"serial,omitempty"`
	DeviceClass       string      `json:"deviceClass,omitempty"`
	ClassCode         string      `json:"classCode,omitempty"`
	ClassName         string      `json:"className"`
	DeviceSubclass    string      `json:"deviceSubclass,omitempty"`
	DeviceProtocol    string      `json:"deviceProtocol,omitempty"`
	Revision          string      `json:"revision,omitempty"`
	SubsystemVendorID string      `json:"subsystemVendorId,omitempty"`
	SubsystemDeviceID string      `json:"subsystemDeviceId,omitempty"`
	USBVersion        string      `json:"usbVersion,omitempty"`
	Speed             string      `json:"speed,omitempty"`
	BusNumber         string      `json:"busNumber,omitempty"`
	DeviceNumber      string      `json:"deviceNumber,omitempty"`
	MaxPower          string      `json:"maxPower,omitempty"`
	Authorized        string      `json:"authorized,omitempty"`
	Removable         string      `json:"removable,omitempty"`
	Driver            string      `json:"driver,omitempty"`
	DriverOverride    string      `json:"driverOverride,omitempty"`
	IRQ               string      `json:"irq,omitempty"`
	NUMANode          string      `json:"numaNode,omitempty"`
	IOMMUGroup        string      `json:"iommuGroup,omitempty"`
	CurrentLinkSpeed  string      `json:"currentLinkSpeed,omitempty"`
	CurrentLinkWidth  string      `json:"currentLinkWidth,omitempty"`
	MaxLinkSpeed      string      `json:"maxLinkSpeed,omitempty"`
	MaxLinkWidth      string      `json:"maxLinkWidth,omitempty"`
	PowerState        string      `json:"powerState,omitempty"`
	Modalias          string      `json:"modalias,omitempty"`
	Interfaces        []Interface `json:"interfaces,omitempty"`
	SysfsPath         string      `json:"sysfsPath"`
	Children          []*Node     `json:"children"`
}

type SystemInfo struct {
	Hostname     string `json:"hostname"`
	Architecture string `json:"architecture"`
	Kernel       string `json:"kernel"`
	CPUCount     int    `json:"cpuCount"`
}

type Summary struct {
	USBDevices int `json:"usbDevices"`
	USBBuses   int `json:"usbBuses"`
	PCIDevices int `json:"pciDevices"`
	PCIBridges int `json:"pciBridges"`
	Drivers    int `json:"drivers"`
}

type Snapshot struct {
	GeneratedAt string     `json:"generatedAt"`
	System      SystemInfo `json:"system"`
	Summary     Summary    `json:"summary"`
	USB         []*Node    `json:"usb"`
	PCI         []*Node    `json:"pci"`
	Warnings    []string   `json:"warnings"`
}

type Collector struct {
	USBRoot string
	PCIRoot string
}

func NewCollector(usbRoot, pciRoot string) *Collector {
	return &Collector{USBRoot: usbRoot, PCIRoot: pciRoot}
}

func (c *Collector) Collect() Snapshot {
	usb, usbWarnings := c.collectUSB()
	pci, pciWarnings := c.collectPCI()
	usbFlat, pciFlat := flatten(usb), flatten(pci)
	drivers := map[string]bool{}
	for _, node := range append(usbFlat, pciFlat...) {
		if node.Driver != "" {
			drivers[node.Driver] = true
		}
	}
	summary := Summary{PCIDevices: len(pciFlat), Drivers: len(drivers)}
	for _, node := range usbFlat {
		if node.NodeType == "device" {
			summary.USBDevices++
		}
		if node.NodeType == "root-hub" {
			summary.USBBuses++
		}
	}
	for _, node := range pciFlat {
		if strings.HasPrefix(node.ClassCode, "0604") {
			summary.PCIBridges++
		}
	}
	hostname, err := os.Hostname()
	if err != nil || hostname == "" {
		hostname = "UGOS Pro"
	}
	warnings := append(usbWarnings, pciWarnings...)
	if warnings == nil {
		warnings = []string{}
	}
	return Snapshot{
		GeneratedAt: time.Now().UTC().Format(time.RFC3339Nano),
		System:      SystemInfo{Hostname: hostname, Architecture: runtime.GOARCH, Kernel: readFile("/proc/sys/kernel/osrelease"), CPUCount: runtime.NumCPU()},
		Summary:     summary, USB: usb, PCI: pci, Warnings: warnings,
	}
}

func (c *Collector) collectUSB() ([]*Node, []string) {
	entries, err := os.ReadDir(c.USBRoot)
	if err != nil {
		return []*Node{}, []string{"未找到或无法读取 USB sysfs：" + err.Error()}
	}
	sort.Slice(entries, func(i, j int) bool { return naturalLess(entries[i].Name(), entries[j].Name()) })
	nodes, parents := map[string]*Node{}, map[string]string{}
	for _, entry := range entries {
		name := entry.Name()
		rootMatch, deviceMatch := usbRootPattern.FindStringSubmatch(name), usbDevicePattern.FindStringSubmatch(name)
		if rootMatch == nil && deviceMatch == nil {
			continue
		}
		base := filepath.Join(c.USBRoot, name)
		if rootMatch == nil && !pathExists(filepath.Join(base, "idVendor")) {
			continue
		}
		vendorID := hexValue(readFile(filepath.Join(base, "idVendor")), 4)
		productID := hexValue(readFile(filepath.Join(base, "idProduct")), 4)
		classCode := hexValue(readFile(filepath.Join(base, "bDeviceClass")), 2)
		product := readFile(filepath.Join(base, "product"))
		nodeType := "device"
		if rootMatch != nil {
			nodeType = "root-hub"
		}
		if product == "" {
			if rootMatch != nil {
				product = "USB 根集线器"
			} else {
				product = "USB 设备 " + vendorID + ":" + productID
			}
		}
		manufacturer := readFile(filepath.Join(base, "manufacturer"))
		resolved, _ := filepath.EvalSymlinks(base)
		if resolved == "" {
			resolved = base
		}
		nodes[name] = &Node{
			ID: "usb:" + name, Location: name, NodeType: nodeType, Label: product,
			Subtitle: firstNonEmpty(manufacturer, usbClassName(classCode)), VendorID: vendorID,
			ProductID: productID, Manufacturer: manufacturer, Product: product,
			Serial: readFile(filepath.Join(base, "serial")), DeviceClass: classCode,
			ClassName: usbClassName(classCode), DeviceSubclass: hexValue(readFile(filepath.Join(base, "bDeviceSubClass")), 2),
			DeviceProtocol: hexValue(readFile(filepath.Join(base, "bDeviceProtocol")), 2),
			USBVersion:     readFile(filepath.Join(base, "version")), Speed: readFile(filepath.Join(base, "speed")),
			BusNumber: readFile(filepath.Join(base, "busnum")), DeviceNumber: readFile(filepath.Join(base, "devnum")),
			MaxPower: readFile(filepath.Join(base, "bMaxPower")), Authorized: readFile(filepath.Join(base, "authorized")),
			Removable: readFile(filepath.Join(base, "removable")), Driver: linkName(filepath.Join(base, "driver")),
			Interfaces: c.usbInterfaces(name, entries), SysfsPath: resolved, Children: []*Node{},
		}
		if rootMatch != nil {
			parents[name] = ""
		} else {
			bus, ports := deviceMatch[1], deviceMatch[2]
			if index := strings.LastIndex(ports, "."); index >= 0 {
				parents[name] = bus + "-" + ports[:index]
			} else {
				parents[name] = "usb" + bus
			}
		}
	}
	warnings := []string{}
	if len(nodes) == 0 {
		warnings = append(warnings, "没有检测到 USB 设备。")
	}
	return treeify(nodes, parents), warnings
}

func (c *Collector) usbInterfaces(deviceName string, entries []os.DirEntry) []Interface {
	result := []Interface{}
	for _, entry := range entries {
		name := entry.Name()
		if !strings.HasPrefix(name, deviceName+":") {
			continue
		}
		base := filepath.Join(c.USBRoot, name)
		classCode := hexValue(readFile(filepath.Join(base, "bInterfaceClass")), 2)
		result = append(result, Interface{
			Location: name, Number: readFile(filepath.Join(base, "bInterfaceNumber")),
			AlternateSetting: readFile(filepath.Join(base, "bAlternateSetting")), ClassCode: classCode,
			ClassName: usbClassName(classCode), Subclass: hexValue(readFile(filepath.Join(base, "bInterfaceSubClass")), 2),
			Protocol: hexValue(readFile(filepath.Join(base, "bInterfaceProtocol")), 2),
			Name:     readFile(filepath.Join(base, "interface")), Driver: linkName(filepath.Join(base, "driver")),
		})
	}
	return result
}

func (c *Collector) collectPCI() ([]*Node, []string) {
	entries, err := os.ReadDir(c.PCIRoot)
	if err != nil {
		return []*Node{}, []string{"未找到或无法读取 PCI sysfs：" + err.Error()}
	}
	sort.Slice(entries, func(i, j int) bool { return naturalLess(entries[i].Name(), entries[j].Name()) })
	known := map[string]bool{}
	for _, entry := range entries {
		if pciBDFPattern.MatchString(entry.Name()) {
			known[entry.Name()] = true
		}
	}
	nodes, parents := map[string]*Node{}, map[string]string{}
	for _, entry := range entries {
		bdf := entry.Name()
		if !known[bdf] {
			continue
		}
		base := filepath.Join(c.PCIRoot, bdf)
		vendorID := hexValue(readFile(filepath.Join(base, "vendor")), 4)
		deviceID := hexValue(readFile(filepath.Join(base, "device")), 4)
		classCode := hexValue(readFile(filepath.Join(base, "class")), 6)
		className, vendorName := pciClassName(classCode), commonPCIVendors[vendorID]
		resolved, _ := filepath.EvalSymlinks(base)
		if resolved == "" {
			resolved = base
		}
		numa := readFile(filepath.Join(base, "numa_node"))
		if numa == "-1" {
			numa = ""
		}
		nodes[bdf] = &Node{
			ID: "pci:" + bdf, Location: bdf, NodeType: map[bool]string{true: "bridge", false: "device"}[strings.HasPrefix(classCode, "0604")],
			Label: className, Subtitle: joinNonEmpty(" · ", vendorName, vendorID+":"+deviceID),
			VendorID: vendorID, DeviceID: deviceID, VendorName: vendorName, ClassCode: classCode,
			ClassName: className, Revision: hexValue(readFile(filepath.Join(base, "revision")), 2),
			SubsystemVendorID: hexValue(readFile(filepath.Join(base, "subsystem_vendor")), 4),
			SubsystemDeviceID: hexValue(readFile(filepath.Join(base, "subsystem_device")), 4),
			Driver:            linkName(filepath.Join(base, "driver")), DriverOverride: readFile(filepath.Join(base, "driver_override")),
			IRQ: readFile(filepath.Join(base, "irq")), NUMANode: numa, IOMMUGroup: linkName(filepath.Join(base, "iommu_group")),
			CurrentLinkSpeed: readFile(filepath.Join(base, "current_link_speed")), CurrentLinkWidth: readFile(filepath.Join(base, "current_link_width")),
			MaxLinkSpeed: readFile(filepath.Join(base, "max_link_speed")), MaxLinkWidth: readFile(filepath.Join(base, "max_link_width")),
			PowerState: readFile(filepath.Join(base, "power_state")), Modalias: readFile(filepath.Join(base, "modalias")),
			SysfsPath: resolved, Children: []*Node{},
		}
		parents[bdf] = pciParent(resolved, bdf, known)
	}
	warnings := []string{}
	if len(nodes) == 0 {
		warnings = append(warnings, "没有检测到 PCI/PCIe 设备。")
	}
	return treeify(nodes, parents), warnings
}

func pciParent(resolved, bdf string, known map[string]bool) string {
	parts := strings.FieldsFunc(filepath.ToSlash(resolved), func(r rune) bool { return r == '/' })
	seen := false
	for index := len(parts) - 1; index >= 0; index-- {
		part := parts[index]
		if part == bdf && !seen {
			seen = true
			continue
		}
		if seen && known[part] {
			return part
		}
	}
	return ""
}

func treeify(nodes map[string]*Node, parents map[string]string) []*Node {
	roots := []*Node{}
	for id, node := range nodes {
		parent := parents[id]
		if parentNode, ok := nodes[parent]; ok && parent != id {
			parentNode.Children = append(parentNode.Children, node)
		} else {
			roots = append(roots, node)
		}
	}
	var sortBranch func([]*Node)
	sortBranch = func(items []*Node) {
		sort.Slice(items, func(i, j int) bool { return naturalLess(items[i].Location, items[j].Location) })
		for _, item := range items {
			sortBranch(item.Children)
		}
	}
	sortBranch(roots)
	return roots
}

func flatten(nodes []*Node) []*Node {
	result := []*Node{}
	var walk func([]*Node)
	walk = func(items []*Node) {
		for _, node := range items {
			result = append(result, node)
			walk(node.Children)
		}
	}
	walk(nodes)
	return result
}

func readFile(path string) string {
	file, err := os.Open(path)
	if err != nil {
		return ""
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 1024), 4096)
	if !scanner.Scan() {
		return ""
	}
	value := strings.TrimSpace(strings.ReplaceAll(scanner.Text(), "\x00", ""))
	return strings.Map(func(r rune) rune {
		if r == '\t' || r >= 32 {
			return r
		}
		return -1
	}, value)
}

func pathExists(path string) bool { _, err := os.Stat(path); return err == nil }

func linkName(path string) string {
	resolved, err := filepath.EvalSymlinks(path)
	if err != nil {
		return ""
	}
	return filepath.Base(resolved)
}

func hexValue(value string, width int) string {
	value = strings.TrimPrefix(strings.ToLower(strings.TrimSpace(value)), "0x")
	if value == "" {
		return ""
	}
	number, err := strconv.ParseUint(value, 16, 64)
	if err != nil {
		return value
	}
	return fmt.Sprintf("%0*x", width, number)
}

func usbClassName(value string) string {
	number, err := strconv.ParseInt(value, 16, 32)
	if err == nil {
		if name, ok := usbClasses[int(number)]; ok {
			return name
		}
	}
	return "未知 USB 设备"
}

func pciClassName(value string) string {
	value = strings.TrimPrefix(strings.ToLower(value), "0x")
	number, err := strconv.ParseInt(value, 16, 32)
	if err != nil {
		return "未知 PCI 设备"
	}
	base, subclass := int(number>>16)&0xff, int(number>>8)&0xff
	if name, ok := pciSubclasses[(base<<8)|subclass]; ok {
		return name
	}
	if name, ok := pciBaseClasses[base]; ok {
		return name
	}
	return "未知 PCI 设备"
}

func firstNonEmpty(values ...string) string {
	for _, value := range values {
		if value != "" {
			return value
		}
	}
	return ""
}

func joinNonEmpty(separator string, values ...string) string {
	result := []string{}
	for _, value := range values {
		if value != "" {
			result = append(result, value)
		}
	}
	return strings.Join(result, separator)
}

func naturalLess(left, right string) bool {
	leftParts, rightParts := splitNatural(left), splitNatural(right)
	for index := 0; index < len(leftParts) && index < len(rightParts); index++ {
		if leftParts[index] == rightParts[index] {
			continue
		}
		leftNumber, leftErr := strconv.Atoi(leftParts[index])
		rightNumber, rightErr := strconv.Atoi(rightParts[index])
		if leftErr == nil && rightErr == nil {
			return leftNumber < rightNumber
		}
		return strings.ToLower(leftParts[index]) < strings.ToLower(rightParts[index])
	}
	return len(leftParts) < len(rightParts)
}

var naturalPattern = regexp.MustCompile(`\d+|\D+`)

func splitNatural(value string) []string { return naturalPattern.FindAllString(value, -1) }
