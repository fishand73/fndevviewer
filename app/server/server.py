#!/usr/bin/env python3
"""HTTP service for FN Device Viewer.

On fnOS the service listens on a Unix socket registered with the unified
gateway.  A TCP listener is available only for local development and tests.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import signal
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

try:
    from .hardware import HardwareCollector
except ImportError:  # Direct execution on fnOS.
    from hardware import HardwareCollector


APP_PREFIX = "/app/fndevviewer"
APP_VERSION = "1.0.4"


class SnapshotCache:
    def __init__(self, collector: HardwareCollector, ttl_seconds: float = 1.0) -> None:
        self.collector = collector
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._snapshot: dict[str, Any] | None = None
        self._created = 0.0

    def get(self, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if force or self._snapshot is None or now - self._created >= self.ttl_seconds:
                self._snapshot = self.collector.collect()
                self._created = now
            return self._snapshot


class DeviceViewerHandler(BaseHTTPRequestHandler):
    server_version = "FNDeviceViewer"
    sys_version = ""
    web_root = Path(__file__).resolve().parent.parent / "web"
    cache = SnapshotCache(HardwareCollector())
    allow_unauthenticated = False

    def address_string(self) -> str:
        """Return a safe peer label for TCP and Unix-domain clients.

        BaseHTTPRequestHandler assumes client_address is a TCP tuple. fnOS
        connects through an unnamed Unix socket, whose peer address is an
        empty string; indexing it would abort the response before any status
        line reaches the gateway.
        """
        address = self.client_address
        if isinstance(address, tuple):
            return str(address[0]) if address else "local-gateway"
        if isinstance(address, str):
            return address or "local-gateway"
        return "local-gateway"

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        path = unquote(urlsplit(self.path).path)
        if path == f"{APP_PREFIX}/api/health":
            self._send_json({"ok": True, "version": APP_VERSION})
            return
        if not self._is_admin_request():
            self._send_json(
                {"error": "forbidden", "message": "仅 fnOS 管理员可以查看硬件信息。"},
                status=403,
            )
            return
        if path == f"{APP_PREFIX}/api/hardware":
            force = urlsplit(self.path).query == "refresh=1"
            try:
                self._send_json(self.cache.get(force=force))
            except Exception as exc:  # Keep the UI useful if a single kernel file is unusual.
                self.log_error("hardware collection failed: %s", exc)
                self._send_json(
                    {"error": "collection_failed", "message": "读取硬件信息失败，请查看应用日志。"},
                    status=500,
                )
            return
        self._serve_static(path)

    def do_HEAD(self) -> None:  # noqa: N802
        path = unquote(urlsplit(self.path).path)
        if path == f"{APP_PREFIX}/api/health":
            self.send_response(200)
            self._security_headers()
            self.end_headers()
            return
        self.send_error(405)

    def do_POST(self) -> None:  # noqa: N802
        self._send_json({"error": "method_not_allowed"}, status=405)

    def _is_admin_request(self) -> bool:
        if self.allow_unauthenticated:
            return True
        return self.headers.get("X-Trim-Isadmin", "").strip().lower() == "true"

    def _serve_static(self, path: str) -> None:
        relative = path
        if relative in (APP_PREFIX, f"{APP_PREFIX}/"):
            relative = "index.html"
        elif relative.startswith(f"{APP_PREFIX}/"):
            relative = relative[len(APP_PREFIX) + 1 :]
        else:
            self.send_error(404)
            return

        candidate = (self.web_root / relative).resolve()
        try:
            candidate.relative_to(self.web_root.resolve())
        except ValueError:
            self.send_error(400)
            return
        if not candidate.is_file():
            self.send_error(404)
            return

        mime_type, _ = mimetypes.guess_type(candidate.name)
        mime_type = mime_type or "application/octet-stream"
        if mime_type.startswith("text/") or mime_type in ("application/javascript", "application/json"):
            mime_type += "; charset=utf-8"
        try:
            content = candidate.read_bytes()
        except OSError:
            self.send_error(500)
            return
        self.send_response(200)
        self._security_headers()
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache" if candidate.name == "index.html" else "public, max-age=3600")
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self._security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
        )


_UnixStreamServer = getattr(socketserver, "UnixStreamServer", socketserver.TCPServer)


class ThreadingUnixHTTPServer(socketserver.ThreadingMixIn, _UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self) -> None:
        super().server_bind()
        self.server_name = "localhost"
        self.server_port = 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="FN Device Viewer service")
    parser.add_argument("--socket", default=os.environ.get("FNDV_SOCKET", ""), help="Unix socket path")
    parser.add_argument("--host", default="127.0.0.1", help="Development TCP bind address")
    parser.add_argument("--port", type=int, default=8765, help="Development TCP port")
    parser.add_argument(
        "--web-root",
        default=os.environ.get("FNDV_WEB_ROOT", str(DeviceViewerHandler.web_root)),
        help="Static web root",
    )
    parser.add_argument("--dev", action="store_true", help="Allow local access without fnOS gateway headers")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    DeviceViewerHandler.web_root = Path(args.web_root).resolve()
    DeviceViewerHandler.allow_unauthenticated = args.dev or os.environ.get("FNDV_ALLOW_UNAUTHENTICATED") == "1"

    socket_path: Path | None = None
    if args.socket:
        if not hasattr(socketserver, "UnixStreamServer"):
            print("当前平台不支持 Unix Socket；本地开发请省略 --socket。", file=sys.stderr)
            return 1
        socket_path = Path(args.socket)
        socket_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            socket_path.unlink(missing_ok=True)
        except OSError as exc:
            print(f"无法清理旧 Unix Socket：{exc}", file=sys.stderr)
            return 1
        server: socketserver.BaseServer = ThreadingUnixHTTPServer(str(socket_path), DeviceViewerHandler)
        os.chmod(socket_path, 0o660)
        endpoint = str(socket_path)
    else:
        server = ThreadingHTTPServer((args.host, args.port), DeviceViewerHandler)
        endpoint = f"http://{args.host}:{args.port}{APP_PREFIX}"

    def stop_server(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop_server)
    signal.signal(signal.SIGINT, stop_server)
    print(f"FN Device Viewer {APP_VERSION} listening on {endpoint}", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if socket_path is not None:
            try:
                socket_path.unlink(missing_ok=True)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
