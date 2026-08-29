from __future__ import annotations

import unittest

from app.server.server import DeviceViewerHandler


class DeviceViewerHandlerTests(unittest.TestCase):
    def test_unix_socket_empty_peer_address_is_safe(self) -> None:
        handler = DeviceViewerHandler.__new__(DeviceViewerHandler)
        handler.client_address = ""
        self.assertEqual(handler.address_string(), "local-gateway")

    def test_unix_socket_named_peer_is_preserved(self) -> None:
        handler = DeviceViewerHandler.__new__(DeviceViewerHandler)
        handler.client_address = "/run/fnos-gateway.sock"
        self.assertEqual(handler.address_string(), "/run/fnos-gateway.sock")

    def test_tcp_peer_address_is_preserved(self) -> None:
        handler = DeviceViewerHandler.__new__(DeviceViewerHandler)
        handler.client_address = ("127.0.0.1", 12345)
        self.assertEqual(handler.address_string(), "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
