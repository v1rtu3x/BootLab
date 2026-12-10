#!/usr/bin/env python3
"""Read-only HIL board discovery.

Enumerates ST-LINK debug probes and their virtual COM ports from sysfs/udev
and prints a JSON report. This script performs **no writes**: it never opens
an SWD session, never touches option bytes, and never flashes anything.

Optional enrichment: if ``st-info`` is installed it is invoked for probe
details (read-only). Its absence is reported, not an error.

Usage:
    python scripts/hil/discover_board.py [--config config/hil.local.yaml]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

STLINK_VENDOR = "0483"
STLINK_PRODUCTS = {"374e": "STLINK-V3", "3748": "STLINK-V2", "374b": "STLINK-V2-1"}
SYSFS_USB = Path("/sys/bus/usb/devices")


def _udevadm_properties(device_path: str) -> dict[str, str]:
    try:
        out = subprocess.run(
            ["udevadm", "info", "-q", "property", device_path],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    props = {}
    for line in out.stdout.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            props[key] = value
    return props


def _tty_for_probe(usb_device: str) -> str | None:
    """Return the tty node (e.g. /dev/ttyACM0) associated with a USB device."""
    device_dir = SYSFS_USB / usb_device
    for child in sorted(device_dir.glob(f"{usb_device}:*")):
        tty_dir = child / "tty"
        if tty_dir.is_dir():
            for tty in sorted(tty_dir.iterdir()):
                return f"/dev/{tty.name}"
    return None


def discover_probes() -> list[dict[str, str | None]]:
    probes = []
    for device in sorted(SYSFS_USB.iterdir()):
        # Only root USB devices carry the probe identity; interface nodes
        # ("2-3:1.0") would appear as duplicate probes with empty serials.
        if ":" in device.name:
            continue
        uevent_path = device / "uevent"
        if not uevent_path.is_file():
            continue
        uevent = uevent_path.read_text(errors="replace")
        props = dict(
            line.split("=", 1)
            for line in uevent.splitlines()
            if "=" in line
        )
        product = props.get("PRODUCT", "")
        parts = product.split("/")
        # sysfs reports IDs as hex without leading zeros ("483" == 0x0483).
        if len(parts) < 2 or int(parts[0], 16) != int(STLINK_VENDOR, 16):
            continue
        product_id = parts[1].lower().zfill(4)
        if product_id not in STLINK_PRODUCTS:
            continue
        udev = _udevadm_properties(str(device))
        probes.append(
            {
                "usb_device": device.name,
                "model": STLINK_PRODUCTS[product_id],
                "usb_id": f"{STLINK_VENDOR}:{product_id}",
                "serial": udev.get("ID_SERIAL_SHORT") or props.get("SERIAL", ""),
                "tty": _tty_for_probe(device.name),
                "authorized": (device / "authorized").read_text().strip()
                if (device / "authorized").exists()
                else None,
            }
        )
    return probes


def st_info_probe() -> dict[str, str] | None:
    """Read-only ``st-info --probe`` enrichment; None if st-info is absent."""
    if shutil.which("st-info") is None:
        return None
    try:
        out = subprocess.run(
            ["st-info", "--probe"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"error": "st-info --probe failed or timed out"}
    return {"raw": out.stdout.strip(), "exit": str(out.returncode)}


def load_allowlist(config_path: Path) -> list[str]:
    try:
        import yaml  # PyYAML is a project dependency
    except ImportError:
        return []
    if not config_path.is_file():
        return []
    data = yaml.safe_load(config_path.read_text()) or {}
    return list(data.get("probe_allowlist") or [])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/hil.local.yaml"),
        help="Local board config (for allowlist check only).",
    )
    args = parser.parse_args()

    probes = discover_probes()
    allowlist = load_allowlist(args.config)
    st_info = st_info_probe()

    report = {
        "discovery": "read-only (sysfs/udev; no SWD session, no writes)",
        "probes": [
            {
                **probe,
                "allowlisted": probe["serial"] in allowlist if allowlist else None,
            }
            for probe in probes
        ],
        "st_info": st_info,
        "allowlist_configured": bool(allowlist),
    }
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")

    if not probes:
        print("warning: no ST-LINK probe found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
