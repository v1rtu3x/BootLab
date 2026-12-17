#!/usr/bin/env python3
"""Check the signed CM7 corpus header and physical bounds after imgtool verification."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from bootlab.backends.hil_config import HilPartitions

_HEADER = struct.Struct("<IIHHIIBBHI")
_MAGIC = 0x96F3B83D
_HEADER_SIZE = 0x400
_PROGRAM_WORD = 32


def inspect_image(data: bytes, expected_version: str, build_id: str) -> dict:
    partitions = HilPartitions()
    if not _HEADER.size <= len(data) <= partitions.slot0_image_limit:
        raise ValueError("signed image is outside usable CM7 slot bounds")
    magic, load, header, protected, payload, flags, major, minor, revision, build = (
        _HEADER.unpack_from(data)
    )
    if magic != _MAGIC or header != _HEADER_SIZE or load or flags:
        raise ValueError("unexpected CM7 image magic, layout, load address, or flags")
    if not payload or header + payload + protected + 4 > len(data):
        raise ValueError("signed image is missing its payload or TLV metadata")
    version = f"{major}.{minor}.{revision}"
    if version != expected_version or build != 0:
        raise ValueError(
            f"signed header version {version}+{build} does not match {expected_version}+0"
        )
    body = data[header : header + payload]
    if (
        expected_version.encode() + b"\0" not in body
        or build_id.encode() + b"\0" not in body
    ):
        raise ValueError("app version or build ID is absent from the signed payload")
    programmed_bytes = (len(data) + _PROGRAM_WORD - 1) // _PROGRAM_WORD * _PROGRAM_WORD
    if programmed_bytes > partitions.slot0_image_limit:
        raise ValueError("programming-word rounding exceeds usable slot space")
    return {
        "header_version": version,
        "header_bytes": header,
        "slot_bytes": partitions.slot1[1],
        "program_word_bytes": _PROGRAM_WORD,
        "programmed_bytes": programmed_bytes,
        "signed_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("version", choices=("1.0.0", "2.0.0"))
    parser.add_argument("build_id")
    args = parser.parse_args()
    try:
        with args.image.open("rb") as source:
            data = source.read(HilPartitions().slot0_image_limit + 1)
        print(json.dumps(inspect_image(data, args.version, args.build_id)))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Invalid CM7 update image: {exc}\n")


if __name__ == "__main__":
    main()
