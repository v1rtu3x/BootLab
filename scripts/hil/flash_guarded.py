#!/usr/bin/env python3
"""Guarded flash and readback verification for the HIL board (PR 02 Day 06).

Refuses to write unless:
  - discovery finds exactly one ST-LINK probe whose serial is on the
    allowlist in config/hil.local.yaml,
  - RDP is confirmed level 0 (0xAA),
  - every image fits its declared partition,
  - the signed application passes `imgtool verify` against the public key.

After programming, each written region is read back and compared by SHA-256.
Run `--dry-run` to execute every check without writing to the board.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

from discover_board import discover_probes  # noqa: E402

OUT_DIR = REPO_ROOT / "out/hil-m7"
BOOT_ADDR = 0x08000000
SLOT0_ADDR = 0x08040000
BOOT_MAX = 0x40000
USABLE_SLOT0 = 0x20000  # 512 KiB slot0 minus 3 trailer sectors (384 KiB)


def run(cmd: list[str], timeout: int = 120) -> str:
    proc = subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout, check=False
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return proc.stdout + proc.stderr


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_rdp() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "opt.bin"
        run(
            ["st-flash", "--connect-under-reset", "--area=option", "read", str(out), "32"],
            timeout=30,
        )
        rdp = out.read_bytes()[1]
    if rdp != 0xAA:
        raise RuntimeError(f"RDP level is not 0 (got 0x{rdp:02x}); refusing to proceed")
    return "0xAA (level 0)"


def flash_image(bin_path: Path, address: int, timeout: int) -> dict:
    data = bin_path.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        readback = Path(tmp) / "readback.bin"
        run(
            [
                "st-flash", "--connect-under-reset",
                "read", str(readback), hex(address), hex(len(data)),
            ],
            timeout=60,
        )
        rb = readback.read_bytes()
    if rb[: len(data)] != data or any(rb[len(data):]):
        raise RuntimeError(
            f"readback mismatch at {hex(address)}: "
            f"wrote {sha256(data)}, read prefix {sha256(rb[:len(data)])}"
        )
    return {
        "file": str(bin_path),
        "address": f"0x{address:08x}",
        "bytes": len(data),
        "sha256": sha256(data),
        "readback_verified": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config/hil.local.yaml")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", type=Path, help="write flash report JSON here")
    args = parser.parse_args()

    cfg = yaml.safe_load(args.config.read_text()) or {}
    allowlist = cfg.get("probe_allowlist") or []
    timeouts = cfg.get("timeouts") or {}

    probes = discover_probes()
    if len(probes) != 1 or not probes[0]["serial"] or probes[0]["serial"] not in allowlist:
        raise SystemExit(f"Refusing: expected exactly one allowlisted probe, got {probes}")
    serial = probes[0]["serial"]
    print(f"probe verified: {probes[0]['model']} serial={serial}")

    rdp = check_rdp()
    print(f"RDP check: {rdp}")

    boot_bin = OUT_DIR / "mcuboot-zephyr.bin"
    app_bin = OUT_DIR / "app_m7-zephyr.signed.bin"
    for path in (boot_bin, app_bin):
        if not path.is_file():
            raise SystemExit(f"Missing build artifact: {path} (run build_smoke.sh first)")
    if boot_bin.stat().st_size > BOOT_MAX:
        raise SystemExit("MCUboot image exceeds 2-sector boot partition")
    if app_bin.stat().st_size > USABLE_SLOT0:
        raise SystemExit("Signed app exceeds usable slot0 payload")

    pub_key = REPO_ROOT / "firmware/hil/keys/ecdsa-p256-dev-public.pem"
    run(["imgtool", "verify", "-k", str(pub_key), str(app_bin)], timeout=30)
    print("imgtool signature verification: OK")

    report = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "probe_serial": serial,
        "rdp": rdp,
        "dry_run": args.dry_run,
        "writes": [],
    }

    if not args.dry_run:
        flash_timeout = timeouts.get("flash_write", 120)
        run(["st-flash", "--connect-under-reset", "erase", hex(SLOT0_ADDR), hex(0x80000)], timeout=flash_timeout)
        run(["st-flash", "--connect-under-reset", "erase", hex(BOOT_ADDR), hex(BOOT_MAX)], timeout=flash_timeout)
        run(["st-flash", "--connect-under-reset", "write", str(boot_bin), hex(BOOT_ADDR)], timeout=flash_timeout)
        report["writes"].append(flash_image(boot_bin, BOOT_ADDR, flash_timeout))
        print(f"boot written + readback verified ({boot_bin.stat().st_size} B)")

        run(["st-flash", "--connect-under-reset", "write", str(app_bin), hex(SLOT0_ADDR)], timeout=flash_timeout)
        report["writes"].append(flash_image(app_bin, SLOT0_ADDR, flash_timeout))
        print(f"signed app written + readback verified ({app_bin.stat().st_size} B)")

        run(["st-flash", "--connect-under-reset", "reset"], timeout=30)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n")
    print("dry-run complete: no writes performed" if args.dry_run else "flash + readback OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
