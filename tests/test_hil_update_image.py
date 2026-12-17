from __future__ import annotations

import hashlib
import runpy
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
inspect_image = runpy.run_path(str(ROOT / "scripts/hil/validate_update_image.py"))[
    "inspect_image"
]
BUILD = "abcdef123456"


def image(*, version=2, header_size=0x400, flags=0, payload=None):
    if payload is None:
        payload = b"2.0.0\0abcdef123456\0"
    header = struct.pack(
        "<IIHHIIBBHI",
        0x96F3B83D,
        0,
        header_size,
        0,
        len(payload),
        flags,
        version,
        0,
        0,
        0,
    )
    return header.ljust(header_size, b"\0") + payload + b"\x07\x69\x04\x00"


def test_signed_geometry_and_reference_hash():
    data = image()
    report = inspect_image(data, "2.0.0", BUILD)
    assert report["header_version"] == "2.0.0"
    assert report["header_bytes"] == 0x400
    assert report["slot_bytes"] == 0x80000
    assert report["program_word_bytes"] == 32
    assert 0 <= report["programmed_bytes"] - len(data) < 32
    assert report["programmed_bytes"] % 32 == 0
    assert report["sha256"] == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    "data, message",
    [
        (b"", "slot bounds"),
        (image() + bytes(0x20000), "slot bounds"),
        (image(header_size=0x200), "layout"),
        (image(flags=1), "flags"),
        (image()[:-1], "TLV metadata"),
        (image(version=1), "header version"),
        (image(payload=b"2.0.0\0another-build\0"), "absent from the signed payload"),
    ],
)
def test_incompatible_update_artifacts_are_rejected(data, message):
    with pytest.raises(ValueError, match=message):
        inspect_image(data, "2.0.0", BUILD)
