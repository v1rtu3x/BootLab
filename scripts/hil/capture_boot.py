#!/usr/bin/env python3
"""Capture the HIL app banner across repeated board resets (PR 02 Day 06).

Uses stdlib ``termios`` (no pyserial dependency) and ``st-flash reset`` for
hardware resets (NRST). Records raw UART output per cycle and checks for the
expected HIL_BANNER and HIL_SELF_TEST markers.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import select
import sys
import termios
import time
from datetime import datetime, timezone
from pathlib import Path

from discover_board import discover_probes

from bootlab.backends.hil_config import HilBoardConfig, HilConfigError
from bootlab.backends.hil_transport import HilTransport, HilTransportError, board_lease

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_for(fd: int, duration: float) -> bytes:
    buf = bytearray()
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], max(0.0, deadline - time.monotonic()))
        if ready:
            try:
                chunk = os.read(fd, 4096)
            except BlockingIOError:
                continue
            if not chunk:
                raise HilTransportError("UART disconnected during capture")
            buf.extend(chunk)
    return bytes(buf)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--config", type=Path, default=REPO_ROOT / "config/hil.local.yaml"
    )
    parser.add_argument("--enable-hil", action="store_true")
    parser.add_argument("--port", type=Path, help="require this configured UART")
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--settle", type=float, help="override configured UART timeout")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not args.enable_hil:
        parser.error("hardware access requires --enable-hil")
    if args.cycles < 1:
        parser.error("--cycles must be positive")
    if args.settle is not None and (not math.isfinite(args.settle) or args.settle <= 0):
        parser.error("--settle must be a finite positive duration")
    raw_path = args.out.with_suffix(".log")
    if raw_path == args.out:
        parser.error("--out must not be the same path as the raw .log file")
    try:
        config = HilBoardConfig.from_file(args.config)
        with board_lease(
            config, discover_probes, enabled=args.enable_hil, port=args.port
        ) as transport:
            return capture(transport, args.cycles, args.settle, args.out, raw_path)
    except (HilConfigError, HilTransportError, OSError, termios.error) as exc:
        parser.exit(1, f"HIL error: {exc}\n")


def capture(
    transport: HilTransport, count: int, settle: float | None, out: Path, raw_path: Path
) -> int:
    timeouts = transport.config.timeouts
    duration = timeouts.uart_boot_banner if settle is None else settle
    out.parent.mkdir(parents=True, exist_ok=True)
    cycles = []
    with transport.open_uart() as fd, raw_path.open("wb") as raw:
        for idx in range(1, count + 1):
            termios.tcflush(fd, termios.TCIOFLUSH)
            transport.st_flash("reset", timeout=timeouts.probe_connect)
            data = read_for(fd, duration)
            raw.write(f"--- cycle {idx} ---\n".encode())
            raw.write(data)
            text = data.decode("utf-8", errors="replace")
            lines = text.splitlines()
            banner = next((ln for ln in lines if "HIL_BANNER" in ln), None)
            self_test = next((ln for ln in lines if "HIL_SELF_TEST" in ln), None)
            cycles.append(
                {
                    "cycle": idx,
                    "reset_method": "st-flash reset (NRST)",
                    "banner": banner,
                    "self_test": self_test,
                    "mcuboot_lines": [
                        ln
                        for ln in lines
                        if ln.strip() and ln not in (banner, self_test)
                    ],
                }
            )
            print(f"cycle {idx}: {banner!r} | {self_test!r}")
    passed = (
        count > 0
        and len(cycles) == count
        and all(
            c["banner"] and c["self_test"] == "HIL_SELF_TEST status=pass"
            for c in cycles
        )
    )
    report = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "port": str(transport.identity.uart),
        "board_alias": transport.config.board_alias,
        "cycles_requested": count,
        "all_banners_observed": passed,
        "cycles": cycles,
        "raw_log": str(raw_path),
    }
    out.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
