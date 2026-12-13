#!/usr/bin/env python3
"""Validate the H755 flash layout and MCUboot image bounds (PR 02 Day 05).

Checks the partition table in ``partitions.dtsi`` against physical STM32H755
geometry (2 MiB, two 1 MiB banks, 128 KiB erase sectors, 32-byte words):
alignment, non-overlap, bounds, cross-bank slot placement, trailer capacity,
image size limit, and executable vector location.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

FLASH_BASE = 0x08000000
FLASH_SIZE = 0x200000
BANK_SIZE = 0x100000
SECTOR_SIZE = 0x20000
PROGRAM_WORD = 0x20
MCUboot_MAGIC = 0x96F3B83D
MIN_VECTOR_ALIGN = 0x200
TRAILER_SECTORS = 3
BOOT_SECTORS = 2


@dataclass
class Partition:
    label: str
    offset: int
    size: int

    @property
    def end(self) -> int:
        return self.offset + self.size

    @property
    def bank(self) -> int:
        return self.offset // BANK_SIZE


def parse_partitions(dtsi: Path) -> list[Partition]:
    text = dtsi.read_text()
    pattern = re.compile(
        r"(\w+):\s*partition@[0-9a-fA-F]+\s*\{\s*"
        r'label\s*=\s*"([^"]+)"\s*;\s*'
        r"reg\s*=\s*<([0-9a-fA-Fx]+)\s+([0-9a-fA-Fx]+)>;",
        re.MULTILINE,
    )
    parts = [
        Partition(m.group(2), int(m.group(3), 0), int(m.group(4), 0))
        for m in pattern.finditer(text)
    ]
    if not parts:
        raise ValueError(f"no partitions found in {dtsi}")
    return parts


def check_layout(parts: list[Partition], image_path: Path | None = None) -> dict:
    errors: list[str] = []
    by_label = {p.label: p for p in parts}

    for name in ("boot", "image-0", "image-1", "scratch"):
        if name not in by_label:
            errors.append(f"missing required partition {name}")

    for p in parts:
        if p.offset % SECTOR_SIZE or p.size % SECTOR_SIZE:
            errors.append(f"{p.label}: not 128 KiB sector aligned")
        if p.offset < 0 or p.end > FLASH_SIZE:
            errors.append(f"{p.label}: outside 2 MiB flash bounds")
        if p.size == 0:
            errors.append(f"{p.label}: empty partition")
        if p.end <= FLASH_SIZE and p.bank != (p.end - 1) // BANK_SIZE:
            errors.append(f"{p.label}: straddles the 1 MiB flash bank boundary")

    for i, a in enumerate(parts):
        for b in parts[i + 1 :]:
            if max(a.offset, b.offset) < min(a.end, b.end):
                errors.append(f"overlap: {a.label} and {b.label}")

    slot0 = by_label.get("image-0")
    slot1 = by_label.get("image-1")
    scratch = by_label.get("scratch")
    boot = by_label.get("boot")

    if boot and boot.size != BOOT_SECTORS * SECTOR_SIZE:
        errors.append(f"boot: expected {BOOT_SECTORS} sectors, got {boot.size}")
    if slot0 and slot1 and slot0.bank == slot1.bank:
        errors.append("slot0 and slot1 must reside in different flash banks")
    if slot1 and scratch and slot1.end > scratch.offset:
        errors.append("scratch must sit at or after the end of slot1")

    usable_payload = None
    if slot0:
        usable_payload = slot0.size - TRAILER_SECTORS * SECTOR_SIZE
        if usable_payload <= 0:
            errors.append("slot0 has no room for image payload after trailer")

    image_info = None
    if image_path and slot0 and not errors:
        data = image_path.read_bytes()
        if len(data) < 32:
            errors.append("image too small for MCUboot header")
        else:
            (magic, load_addr, hdr_size, _prot, img_size, _flags) = struct.unpack_from(
                "<IIHHII", data, 0
            )
            if magic != MCUboot_MAGIC:
                errors.append(f"bad MCUboot magic 0x{magic:08x}")
            if hdr_size % PROGRAM_WORD or hdr_size < 32:
                errors.append(f"invalid header size 0x{hdr_size:x}")
            if hdr_size % MIN_VECTOR_ALIGN:
                errors.append(
                    f"header size 0x{hdr_size:x} leaves vector table misaligned"
                )
            if len(data) > usable_payload:
                errors.append(
                    f"signed image ({len(data)} B) exceeds usable slot0 "
                    f"payload ({usable_payload} B)"
                )
            vector_addr = FLASH_BASE + slot0.offset + hdr_size
            image_info = {
                "signed_size": len(data),
                "header_size": hdr_size,
                "payload_size": img_size,
                "load_addr": load_addr,
                "vector_address": f"0x{vector_addr:08x}",
            }

    if errors:
        raise ValueError("; ".join(errors))

    return {
        "valid": True,
        "usable_slot0_payload_bytes": usable_payload,
        "trailer_sectors": TRAILER_SECTORS,
        "partitions": [
            {"label": p.label, "offset": p.offset, "size": p.size, "bank": p.bank}
            for p in parts
        ],
        "image": image_info,
    }


def run_self_test() -> None:
    good = [
        Partition("boot", 0x000000, 0x40000),
        Partition("image-0", 0x040000, 0x80000),
        Partition("image-1", 0x100000, 0x80000),
        Partition("scratch", 0x180000, 0x20000),
    ]
    check_layout(good)

    bad_cases = [
        good[:1] + [Partition("image-0", 0x030000, 0x80000)] + good[2:],
        good[:1] + [Partition("image-0", 0x0C0000, 0x80000)] + good[2:],
        good[:1] + [Partition("image-0", 0x140000, 0x80000)] + good[2:],
        good + [Partition("duplicate", 0x180000, 0x20000)],
        good + [Partition("outside", 0x200000, 0x20000)],
    ]
    for idx, case in enumerate(bad_cases):
        try:
            check_layout(case)
        except ValueError:
            continue
        raise AssertionError(f"self-test case {idx} should have failed")
    print("layout validator self-test: 1 valid + 5 invalid cases behaved as expected")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dtsi", type=Path)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return 0
    if not args.dtsi:
        parser.error("--dtsi is required unless --self-test is used")
    try:
        report = check_layout(parse_partitions(args.dtsi), args.image)
    except (ValueError, OSError) as exc:
        print(f"LAYOUT INVALID: {exc}", file=sys.stderr)
        return 1
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
