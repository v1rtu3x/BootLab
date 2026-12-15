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

from bootlab.backends.hil_discovery import discover_probes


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
