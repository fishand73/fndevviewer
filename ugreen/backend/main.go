package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"sync"
	"syscall"
	"time"
)

const appVersion = "1.0.4"

type snapshotCache struct {
	mu        sync.Mutex
	value     Snapshot
	created   time.Time
	collector *Collector
}

func (c *snapshotCache) get(force bool) Snapshot {
	c.mu.Lock()
	defer c.mu.Unlock()
	if force || c.created.IsZero() || time.Since(c.created) >= time.Second {
		c.value = c.collector.Collect()
		c.created = time.Now()
	}
	return c.value
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(value); err != nil {
		log.Printf("encode response: %v", err)
	}
}

func onlyGET(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			writeJSON(w, http.StatusMethodNotAllowed, map[string]string{"message": "Method not allowed"})
			return
		}
		next(w, r)
	}
}

func main() {
	port := flag.Int("port", 21083, "HTTP service port")
	usbRoot := flag.String("usb-root", "/sys/bus/usb/devices", "USB sysfs directory")
	pciRoot := flag.String("pci-root", "/sys/bus/pci/devices", "PCI sysfs directory")
	flag.Parse()
	if *port < 1 || *port > 65535 {
		log.Fatalf("invalid port: %d", *port)
	}

	cache := &snapshotCache{collector: NewCollector(*usbRoot, *pciRoot)}
	mux := http.NewServeMux()
	mux.HandleFunc("/api/health", onlyGET(func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "version": appVersion})
	}))
	mux.HandleFunc("/api/hardware", onlyGET(func(w http.ResponseWriter, r *http.Request) {
		force, _ := strconv.ParseBool(r.URL.Query().Get("refresh"))
		writeJSON(w, http.StatusOK, cache.get(force))
	}))
	mux.HandleFunc("/", func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusNotFound, map[string]string{"message": "Not found"})
	})

	server := &http.Server{
		Addr:              fmt.Sprintf(":%d", *port),
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	go func() {
		<-stop
		ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
		defer cancel()
		if err := server.Shutdown(ctx); err != nil {
			log.Printf("shutdown: %v", err)
		}
	}()

	log.Printf("Hardware Tree Viewer %s listening on %s", appVersion, server.Addr)
	if err := server.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
