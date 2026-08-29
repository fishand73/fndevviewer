#!/usr/bin/env python3
"""Validate the observable fnpack 1.2.3 container invariants."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import struct
import tarfile
from pathlib import Path, PurePosixPath

from build_fpk import manifest_values


def png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("图标不是有效 PNG")
    return struct.unpack(">II", data[16:24])


def safe_names(names: list[str]) -> None:
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ValueError(f"归档包含不安全路径：{name}")


def validate(path: Path) -> None:
    raw = path.read_bytes()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as outer:
        names = outer.getnames()
        safe_names(names)
        required = {"manifest", "app.tgz", "cmd/main", "config/privilege", "config/resource", "ICON.PNG", "ICON_256.PNG"}
        missing = required - set(names)
        if missing:
            raise ValueError(f"FPK 缺少条目：{', '.join(sorted(missing))}")
        manifest = outer.extractfile("manifest").read().decode("utf-8")
        values = manifest_values(manifest)
        app_data = outer.extractfile("app.tgz").read()
        if values.get("checksum") != hashlib.md5(app_data).hexdigest():
            raise ValueError("manifest.checksum 与 app.tgz 不匹配")
        json.loads(outer.extractfile("config/privilege").read().decode("utf-8"))
        json.loads(outer.extractfile("config/resource").read().decode("utf-8"))
        if png_size(outer.extractfile("ICON.PNG").read()) != (64, 64):
            raise ValueError("ICON.PNG 必须是 64×64")
        if png_size(outer.extractfile("ICON_256.PNG").read()) != (256, 256):
            raise ValueError("ICON_256.PNG 必须是 256×256")

    with tarfile.open(fileobj=io.BytesIO(app_data), mode="r:gz") as app:
        app_names = app.getnames()
        safe_names(app_names)
        generated = [name for name in app_names if "__pycache__" in PurePosixPath(name).parts or name.endswith(".pyc")]
        if generated:
            raise ValueError(f"app.tgz 包含 Python 缓存：{', '.join(generated)}")
        required_app = {"server/server.py", "server/hardware.py", "web/index.html", "web/app.js", "web/styles.css", "ui/config", "ui/images/icon_64.png", "ui/images/icon_256.png"}
        missing_app = required_app - set(app_names)
        if missing_app:
            raise ValueError(f"app.tgz 缺少条目：{', '.join(sorted(missing_app))}")
        json.loads(app.extractfile("ui/config").read().decode("utf-8"))
    print(f"验证通过：{path}")
    print(f"文件大小：{len(raw):,} bytes")
    print(f"SHA-256：{hashlib.sha256(raw).hexdigest()}")


def main() -> int:
    parser = argparse.ArgumentParser(description="验证 fnOS FPK")
    parser.add_argument("fpk", type=Path)
    args = parser.parse_args()
    validate(args.fpk.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
