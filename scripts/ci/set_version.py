#!/usr/bin/env python3
"""Synchronize release versions without changing the uv project lock metadata."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def update_json(path: Path, version: str) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    if path.name == "package-lock.json" and "" in data.get("packages", {}):
        data["packages"][""]["version"] = version
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def msi_version(version: str) -> str:
    """WiX/MSI 需要纯数字版本；dev 预发布用 run_number 作为第 4 段，保证可升级。"""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-(.+))?", version)
    if not match:
        raise SystemExit(f"Invalid version for MSI: {version}")
    major = min(int(match.group(1)), 255)
    minor = min(int(match.group(2)), 255)
    patch = min(int(match.group(3)), 65535)
    pre = match.group(4)
    if not pre:
        return f"{major}.{minor}.{patch}"
    numbers = [int(item) for item in re.findall(r"\d+", pre)]
    build = min(numbers[0] if numbers else 0, 65535)
    return f"{major}.{minor}.{patch}.{build}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    args = parser.parse_args()
    match = re.fullmatch(r"v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)", args.version)
    if not match:
        raise SystemExit(f"Invalid semantic version: {args.version}")
    version = match.group(1)

    update_json(ROOT / "desktop/package.json", version)
    lock = ROOT / "desktop/package-lock.json"
    if lock.exists():
        update_json(lock, version)
    conf_path = ROOT / "desktop/src-tauri/tauri.conf.json"
    update_json(conf_path, version)
    conf = json.loads(conf_path.read_text(encoding="utf-8"))
    wix = conf.setdefault("bundle", {}).setdefault("windows", {}).setdefault("wix", {})
    wix["version"] = msi_version(version)
    conf_path.write_text(json.dumps(conf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    cargo = ROOT / "desktop/src-tauri/Cargo.toml"
    text = cargo.read_text(encoding="utf-8")
    text, count = re.subn(r'(?m)^version = "[^"]+"$', f'version = "{version}"', text, count=1)
    if count != 1:
        raise SystemExit("Unable to update Cargo package version")
    cargo.write_text(text, encoding="utf-8")
    (ROOT / "module/version.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    print(f"Release version: {version}")


if __name__ == "__main__":
    main()
