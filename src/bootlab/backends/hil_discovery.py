"""Read-only discovery of ST-LINK probes and their USB serial interfaces."""

from __future__ import annotations

import subprocess
from pathlib import Path

STLINK_VENDOR = "0483"
STLINK_PRODUCTS = {"374e": "STLINK-V3", "3748": "STLINK-V2", "374b": "STLINK-V2-1"}
SYSFS_USB = Path("/sys/bus/usb/devices")


def _udevadm_properties(device_path: Path) -> dict[str, str]:
    try:
        out = subprocess.run(
            ["udevadm", "info", "-q", "property", str(device_path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if out.returncode:
        return {}
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)


def discover_probes() -> list[dict[str, str | None]]:
    probes = []
    for device in sorted(SYSFS_USB.iterdir()):
        uevent = device / "uevent"
        if ":" in device.name or not uevent.is_file():
            continue
        props = dict(
            line.split("=", 1)
            for line in uevent.read_text(errors="replace").splitlines()
            if "=" in line
        )
        parts = props.get("PRODUCT", "").lower().split("/")
        if len(parts) < 2 or parts[0].zfill(4) != STLINK_VENDOR:
            continue
        product = parts[1].zfill(4)
        if product not in STLINK_PRODUCTS:
            continue
        tty_nodes = sorted(device.glob(f"{device.name}:*/tty/*"))
        udev = _udevadm_properties(device)
        authorized = device / "authorized"
        probes.append(
            {
                "usb_device": device.name,
                "model": STLINK_PRODUCTS[product],
                "usb_id": f"{STLINK_VENDOR}:{product}",
                "serial": udev.get("ID_SERIAL_SHORT") or props.get("SERIAL") or "",
                "tty": f"/dev/{tty_nodes[0].name}" if len(tty_nodes) == 1 else None,
                "authorized": authorized.read_text().strip()
                if authorized.exists()
                else None,
            }
        )
    return probes
