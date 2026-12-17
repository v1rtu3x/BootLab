#!/usr/bin/env python3
"""Provision golden firmware under a board lease, with verified readback."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from discover_board import discover_probes

from bootlab.backends.hil_config import HilBoardConfig, HilConfigError
from bootlab.backends.hil_transport import HilTransport, HilTransportError, board_lease

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "out/hil-m7"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_rdp(transport: HilTransport) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "opt.bin"
        transport.st_flash(
            "--area=option",
            "read",
            str(out),
            "32",
            timeout=transport.config.timeouts.probe_connect,
        )
        data = out.read_bytes()
    if len(data) < 2:
        raise HilTransportError("option-byte readback is incomplete")
    if data[1] != 0xAA:
        raise HilTransportError(
            f"RDP level is not 0 (got 0x{data[1]:02x}); refusing to proceed"
        )
    return "0xAA (level 0)"


def verify_readback(
    transport: HilTransport, path: Path, address: int, data: bytes
) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        readback = Path(tmp) / "readback.bin"
        transport.st_flash(
            "read",
            str(readback),
            hex(address),
            hex(len(data)),
            timeout=transport.config.timeouts.probe_connect,
        )
        rb = readback.read_bytes()
    if rb[: len(data)] != data or any(rb[len(data) :]):
        raise HilTransportError(
            f"readback mismatch at {hex(address)}: "
            f"wrote {sha256(data)}, read prefix {sha256(rb[: len(data)])}"
        )
    return {
        "file": str(path),
        "address": f"0x{address:08x}",
        "bytes": len(data),
        "sha256": sha256(data),
        "readback_verified": True,
    }


def provision(
    transport: HilTransport, *, dry_run: bool, output: Path = OUT_DIR
) -> dict:
    config = transport.config
    rdp = check_rdp(transport)
    boot_addr, boot_size = config.partitions.boot
    slot_addr, slot_size = config.partitions.slot0
    pub_key = REPO_ROOT / "firmware/hil/keys/ecdsa-p256-dev-public.pem"
    report = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "board_alias": config.board_alias,
        "rdp": rdp,
        "dry_run": dry_run,
        "writes": [],
    }
    # Verify and write private snapshots of the same bytes, not mutable build outputs.
    with tempfile.TemporaryDirectory() as tmp:
        images = []
        for name, address, limit in (
            ("mcuboot-zephyr.bin", boot_addr, boot_size),
            (
                "app_m7-zephyr.signed.bin",
                slot_addr,
                config.partitions.slot0_image_limit,
            ),
        ):
            with (output / name).open("rb") as source:
                data = source.read(limit + 1)
            if not 0 < len(data) <= limit:
                raise HilTransportError(f"empty or oversized build artifact: {name}")
            snapshot = Path(tmp) / name
            snapshot.write_bytes(data)
            images.append((snapshot, address, data))
        transport.imgtool("verify", "-k", str(pub_key), str(images[1][0]))
        if dry_run:
            return report
        for address, size in ((slot_addr, slot_size), (boot_addr, boot_size)):
            transport.st_flash(
                "erase", hex(address), hex(size), timeout=config.timeouts.flash_erase
            )
        for path, address, data in images:
            transport.st_flash(
                "write", str(path), hex(address), timeout=config.timeouts.flash_write
            )
            report["writes"].append(
                verify_readback(transport, output / path.name, address, data)
            )
        transport.st_flash("reset", timeout=config.timeouts.probe_connect)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=REPO_ROOT / "config/hil.local.yaml"
    )
    parser.add_argument(
        "--enable-hil", action="store_true", help="explicitly permit board access"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="preflight without flash writes"
    )
    parser.add_argument("--out", type=Path, help="write flash report JSON here")
    parser.add_argument("--baseline", choices=("h01", "h02-v1"), default="h01")
    args = parser.parse_args()
    if not args.enable_hil:
        parser.error("hardware access requires --enable-hil")
    try:
        config = HilBoardConfig.from_file(args.config)
        with board_lease(config, discover_probes, enabled=args.enable_hil) as transport:
            output = (
                OUT_DIR if args.baseline == "h01" else REPO_ROOT / "out/hil-update/v1"
            )
            report = provision(transport, dry_run=args.dry_run, output=output)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, indent=2) + "\n")
    except (HilConfigError, HilTransportError, OSError) as exc:
        parser.exit(1, f"HIL error: {exc}\n")
    print(
        "dry-run complete: no flash writes performed"
        if args.dry_run
        else "flash + readback OK"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
