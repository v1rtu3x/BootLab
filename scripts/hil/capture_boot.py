#!/usr/bin/env python3
"""Capture the HIL app banner across repeated board resets (PR 02 Day 06).

Uses stdlib ``termios`` (no pyserial dependency) and ``st-flash reset`` for
hardware resets (NRST). Records raw UART output per cycle and checks for the
expected HIL_BANNER and HIL_SELF_TEST markers.
"""

from __future__ import annotations

import argparse
import json
import os
import select
import subprocess
import sys
import termios
import time
from datetime import datetime, timezone
from pathlib import Path


def open_serial(port: str, baud: int = 115200) -> int:
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    speed = getattr(termios, f"B{baud}")
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0
    attrs[4] = speed
    attrs[5] = speed
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd


def read_for(fd: int, duration: float) -> bytes:
    buf = bytearray()
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], max(0.0, deadline - time.monotonic()))
        if ready:
            chunk = os.read(fd, 4096)
            if chunk:
                buf.extend(chunk)
    return bytes(buf)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--settle", type=float, default=2.0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    raw_path = args.out.with_suffix(".log")
    cycles = []

    fd = open_serial(args.port)
    try:
        for idx in range(1, args.cycles + 1):
            termios.tcflush(fd, termios.TCIOFLUSH)
            proc = subprocess.run(
                ["st-flash", "--connect-under-reset", "reset"], capture_output=True, text=True, timeout=30
            )
            if proc.returncode != 0:
                raise SystemExit(f"st-flash reset failed: {proc.stderr}")
            data = read_for(fd, args.settle)
            with raw_path.open("ab") as f:
                f.write(f"--- cycle {idx} ---\n".encode())
                f.write(data)
            text = data.decode("utf-8", errors="replace")
            lines = text.splitlines()
            banner = next((ln for ln in lines if "HIL_BANNER" in ln), None)
            self_test = next(
                (ln for ln in lines if "HIL_SELF_TEST" in ln), None
            )
            cycles.append(
                {
                    "cycle": idx,
                    "reset_method": "st-flash reset (NRST)",
                    "banner": banner,
                    "self_test": self_test,
                    "mcuboot_lines": [
                        ln for ln in lines
                        if ln.strip() and ln not in (banner, self_test)
                    ],
                }
            )
            print(f"cycle {idx}: {banner!r} | {self_test!r}")
    finally:
        os.close(fd)

    passed = all(
        c["banner"] and c["self_test"] == "HIL_SELF_TEST status=pass"
        for c in cycles
    )
    report = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "port": args.port,
        "cycles_requested": args.cycles,
        "all_banners_observed": passed,
        "cycles": cycles,
        "raw_log": str(raw_path),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
