package main

import (
	"os"
	"path/filepath"
	"testing"
)

func writeTestFile(t *testing.T, root, relative, value string) {
	t.Helper()
	path := filepath.Join(root, relative)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(value+"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestUSBTopology(t *testing.T) {
	root := t.TempDir()
	writeTestFile(t, root, "usb1/idVendor", "1d6b")
	writeTestFile(t, root, "usb1/idProduct", "0002")
	writeTestFile(t, root, "usb1/product", "Root Hub")
	writeTestFile(t, root, "1-2/idVendor", "0781")
	writeTestFile(t, root, "1-2/idProduct", "5581")
	writeTestFile(t, root, "1-2/product", "Flash Drive")

	collector := NewCollector(root, filepath.Join(root, "missing-pci"))
	snapshot := collector.Collect()
	if snapshot.Summary.USBDevices != 1 || snapshot.Summary.USBBuses != 1 {
		t.Fatalf("unexpected summary: %#v", snapshot.Summary)
	}
	if len(snapshot.USB) != 1 || len(snapshot.USB[0].Children) != 1 {
		t.Fatalf("unexpected topology: %#v", snapshot.USB)
	}
	if snapshot.USB[0].Children[0].Label != "Flash Drive" {
		t.Fatalf("unexpected device: %#v", snapshot.USB[0].Children[0])
	}
}

func TestMissingSysfsReturnsWarnings(t *testing.T) {
	root := t.TempDir()
	snapshot := NewCollector(filepath.Join(root, "usb"), filepath.Join(root, "pci")).Collect()
	if len(snapshot.Warnings) != 2 {
		t.Fatalf("expected two warnings, got %#v", snapshot.Warnings)
	}
}
