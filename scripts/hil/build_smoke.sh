#!/usr/bin/env bash
# Clean firmware build smoke test for the HIL CM7 app (PR 02 Day 04).
#
# 1. Verifies the Zephyr and MCUboot revisions against firmware/hil/manifest.lock.yaml.
# 2. Runs two pristine `west build` invocations into fresh directories.
# 3. Retains ELF, MAP, HEX, BIN, size summary, and a SHA-256 manifest.
# 4. Compares the two builds' BIN hashes; a mismatch fails the Day 04 gate.
#
# Usage:
#   ./scripts/hil/build_smoke.sh
# Environment:
#   ZEPHYR_BASE, ZEPHYR_SDK_INSTALL_DIR, HIL_WEST (default: ~/zephyrproject/.venv/bin/west)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
APP_DIR="$REPO_ROOT/firmware/hil/app_m7"
MANIFEST="$REPO_ROOT/firmware/hil/manifest.lock.yaml"
OUT_DIR="$REPO_ROOT/out/hil-m7"
BOARD="${HIL_BOARD:-nucleo_h755zi_q/stm32h755xx/m7}"
VERSION="${HIL_BUILD_VERSION:-0.2.0-dev}"
WEST="${HIL_WEST:-$HOME/zephyrproject/.venv/bin/west}"

export ZEPHYR_BASE="${ZEPHYR_BASE:-$HOME/zephyrproject/zephyr}"
export ZEPHYR_SDK_INSTALL_DIR="${ZEPHYR_SDK_INSTALL_DIR:-$HOME/zephyr-sdk-1.0.1}"
export PATH="$REPO_ROOT/.venv/bin:$PATH"

command -v python >/dev/null || { echo "Error: python not found." >&2; exit 1; }
[[ -x "$WEST" ]] || { echo "Error: west not found at $WEST (set HIL_WEST)." >&2; exit 1; }
[[ -x "$ZEPHYR_SDK_INSTALL_DIR/gnu/arm-zephyr-eabi/bin/arm-zephyr-eabi-gcc" ]] || {
    echo "Error: Zephyr SDK arm toolchain missing at $ZEPHYR_SDK_INSTALL_DIR." >&2
    exit 1
}

# Verify upstream revisions against the pin file before building.
python - "$MANIFEST" "$ZEPHYR_BASE" "$WEST" <<'PY'
import subprocess, sys, yaml

manifest_path, zephyr_base, west = sys.argv[1], sys.argv[2], sys.argv[3]
with open(manifest_path) as f:
    pins = yaml.safe_load(f)

def head(path):
    return subprocess.check_output(
        ["git", "-C", path, "rev-parse", "HEAD"], text=True
    ).strip()

checks = {
    "zephyr": (head(zephyr_base), pins["zephyr"]["revision"]),
    "mcuboot": (head(zephyr_base + "/../bootloader/mcuboot"), pins["mcuboot"]["revision"]),
}
for name, (actual, expected) in checks.items():
    if actual != expected:
        sys.exit(f"Error: {name} revision mismatch: got {actual}, pinned {expected}.")
    print(f"pin verified: {name} {actual[:12]}")
PY

BUILD_ID="$(git -C "$REPO_ROOT" rev-parse --short=12 HEAD)"
WORK="$(mktemp -d /tmp/bootlab-hil-m7-smoke.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT

BIN_HASHES=()
for pass in 1 2; do
    BUILD_DIR="$WORK/build-$pass"
    echo "== pass $pass: pristine build =="
    "$WEST" build -p -b "$BOARD" -d "$BUILD_DIR" "$APP_DIR" -- \
        -DHIL_BUILD_VERSION="$VERSION" -DHIL_BUILD_ID="$BUILD_ID" >/dev/null

    for ext in elf map hex bin; do
        [[ -s "$BUILD_DIR/zephyr/zephyr.$ext" ]] || {
            echo "Error: missing or empty zephyr.$ext in pass $pass." >&2
            exit 1
        }
    done
    [[ -f "$BUILD_DIR/zephyr/zephyr.stat" ]] || {
        echo "Error: missing zephyr.stat in pass $pass." >&2
        exit 1
    }
    BIN_HASHES+=("$(sha256sum "$BUILD_DIR/zephyr/zephyr.bin" | awk '{print $1}')")
done

if [[ "${BIN_HASHES[0]}" != "${BIN_HASHES[1]}" ]]; then
    echo "FAIL: non-reproducible .bin across two clean builds: ${BIN_HASHES[0]} vs ${BIN_HASHES[1]}" >&2
    exit 1
fi
echo "reproducible: pass1 == pass2 bin sha256 ${BIN_HASHES[0]}"

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
cp "$WORK/build-1/zephyr/zephyr."{elf,map,hex,bin,stat} "$OUT_DIR/"

python - "$MANIFEST" "$OUT_DIR" "$BOARD" "$VERSION" "$BUILD_ID" \
    "$ZEPHYR_SDK_INSTALL_DIR/gnu/arm-zephyr-eabi/bin/arm-zephyr-eabi-size" <<'PY'
import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

manifest_path, out_dir, board, version, build_id, size_tool = sys.argv[1:]
out = Path(out_dir)
artifacts = {}
for path in sorted(out.iterdir()):
    if path.name == "smoke-report.json":
        continue
    artifacts[path.name] = {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "bytes": path.stat().st_size,
    }

report = {
    "captured_at": datetime.now(timezone.utc).isoformat(),
    "bootlab_commit": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True
    ).strip(),
    "manifest": str(manifest_path),
    "board": board,
    "version": version,
    "build_id": build_id,
    "clean_builds": 2,
    "reproducible": True,
    "artifacts": artifacts,
}
(out / "smoke-report.json").write_text(json.dumps(report, indent=2) + "\n")

with (out / "SHA256SUMS").open("w") as f:
    for name, info in artifacts.items():
        f.write(f"{info['sha256']}  {name}\n")

size = subprocess.check_output([size_tool, str(out / "zephyr.elf")], text=True)
(out / "size-summary.txt").write_text(size)
print(size, end="")
print(f"artifacts + smoke-report.json written to {out}")
PY
