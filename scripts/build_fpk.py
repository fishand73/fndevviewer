#!/usr/bin/env python3
"""Build a fnOS-compatible .fpk archive without host-specific dependencies."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ("manifest", "app", "cmd", "config/privilege", "config/resource", "wizard", "ICON.PNG", "ICON_256.PNG")
EXCLUDED_NAMES = {".DS_Store", "Thumbs.db"}


def manifest_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"manifest 行缺少等号：{raw_line}")
        key, value = line.split("=", 1)
        key = key.strip()
        if key in values:
            raise ValueError(f"manifest 字段重复：{key}")
        values[key] = value.strip()
    return values


def validate_source() -> dict[str, str]:
    missing = [item for item in REQUIRED if not (ROOT / item).exists()]
    if missing:
        raise FileNotFoundError(f"缺少 FPK 必需路径：{', '.join(missing)}")
    values = manifest_values((ROOT / "manifest").read_text(encoding="utf-8"))
    for key in ("appname", "version", "display_name", "desc", "source"):
        if not values.get(key):
            raise ValueError(f"manifest 缺少字段：{key}")
    if values.get("platform") not in {"x86", "arm", "all"}:
        raise ValueError("manifest.platform 必须是 x86、arm 或 all")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", values["appname"]):
        raise ValueError("manifest.appname 必须是 3–32 位安全字符")
    for path in (ROOT / "config/privilege", ROOT / "config/resource", ROOT / "app/ui/config"):
        json.loads(path.read_text(encoding="utf-8"))
    return values


def iter_paths(root: Path):
    for path in sorted(root.rglob("*"), key=lambda value: value.as_posix()):
        if path.name in EXCLUDED_NAMES or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        yield path


def tar_info(name: str, is_dir: bool, executable: bool = False, size: int = 0) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name=name)
    info.mtime = 0
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    info.mode = 0o755 if is_dir or executable else 0o644
    info.type = tarfile.DIRTYPE if is_dir else tarfile.REGTYPE
    info.size = 0 if is_dir else size
    return info


def add_tree(archive: tarfile.TarFile, source: Path, prefix: str = "", executable_all: bool = False) -> None:
    if prefix:
        archive.addfile(tar_info(prefix.rstrip("/") + "/", True))
    for path in iter_paths(source):
        relative = path.relative_to(source).as_posix()
        name = f"{prefix.rstrip('/')}/{relative}" if prefix else relative
        if path.is_dir():
            archive.addfile(tar_info(name + "/", True))
            continue
        data = path.read_bytes()
        executable = executable_all or path.suffix in {".sh", ".cgi"}
        archive.addfile(tar_info(name, False, executable, len(data)), io.BytesIO(data))


def gzip_tar(build_action) -> bytes:
    output = io.BytesIO()
    with gzip.GzipFile(fileobj=output, mode="wb", filename="", mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as archive:
            build_action(archive)
    return output.getvalue()


def build_app_archive() -> bytes:
    return gzip_tar(lambda archive: add_tree(archive, ROOT / "app"))


def build_fpk(output_path: Path) -> tuple[Path, str]:
    values = validate_source()
    app_archive = build_app_archive()
    checksum = hashlib.md5(app_archive).hexdigest()  # fnpack contract uses MD5 for app.tgz.
    manifest_text = (ROOT / "manifest").read_text(encoding="utf-8").rstrip() + f"\nchecksum={checksum}\n"

    def add_outer(archive: tarfile.TarFile) -> None:
        manifest_data = manifest_text.encode("utf-8")
        archive.addfile(tar_info("manifest", False, False, len(manifest_data)), io.BytesIO(manifest_data))
        archive.addfile(tar_info("app.tgz", False, False, len(app_archive)), io.BytesIO(app_archive))
        add_tree(archive, ROOT / "cmd", "cmd", executable_all=True)
        add_tree(archive, ROOT / "config", "config")
        add_tree(archive, ROOT / "wizard", "wizard")
        for icon_name in ("ICON.PNG", "ICON_256.PNG"):
            data = (ROOT / icon_name).read_bytes()
            archive.addfile(tar_info(icon_name, False, False, len(data)), io.BytesIO(data))

    fpk_data = gzip_tar(add_outer)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_bytes(fpk_data)
    os.replace(temporary, output_path)
    sha256 = hashlib.sha256(fpk_data).hexdigest()
    output_path.with_suffix(output_path.suffix + ".sha256").write_text(f"{sha256}  {output_path.name}\n", encoding="ascii")
    return output_path, sha256


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 FN Device Viewer FPK")
    parser.add_argument("--output", type=Path, help="输出 .fpk 路径")
    args = parser.parse_args()
    values = validate_source()
    default_output = ROOT / "dist" / f"{values['appname']}-{values['version']}.fpk"
    output, sha256 = build_fpk((args.output or default_output).resolve())
    print(f"已生成：{output}")
    print(f"SHA-256：{sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
