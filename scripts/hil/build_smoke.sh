#!/usr/bin/env bash
# Clean signed firmware build smoke test for HIL CM7 + MCUboot (PR 02).
#
# 1. Verifies the Zephyr and MCUboot revisions against firmware/hil/manifest.lock.yaml.
# 2. Validates the flash layout (self-test + board partitions + signed image bounds).
# 3. Runs two pristine `west build --sysbuild` invocations into fresh directories,
#    signing with the git-ignored ECDSA P-256 development key.
# 4. Verifies the signed image against the public verification key.
# 5. Retains ELF, MAP, HEX, signed BIN, bootloader BIN, layout/size reports,
#    and SHA-256 manifests under the selected output directory; compares unsigned payloads.
#
# Usage:
#   ./scripts/hil/build_smoke.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
APP_DIR="$REPO_ROOT/firmware/hil/app_m7"
MANIFEST="$REPO_ROOT/firmware/hil/manifest.lock.yaml"
SIGNING_KEY="$REPO_ROOT/keys/hil/signing/ecdsa-p256-dev.pem"
PUBLIC_KEY="$REPO_ROOT/firmware/hil/keys/ecdsa-p256-dev-public.pem"
DTSI="$APP_DIR/boards/partitions.dtsi"
OUT_DIR="$REPO_ROOT/out/hil-m7"
BOARD="${HIL_BOARD:-nucleo_h755zi_q/stm32h755xx/m7}"
VERSION="${HIL_BUILD_VERSION:-0.2.0-dev}"
WEST="${HIL_WEST:-$HOME/zephyrproject/.venv/bin/west}"

case "${1:-}" in
    "") ;;
    v1) VERSION="1.0.0"; OUT_DIR="$REPO_ROOT/out/hil-update/v1" ;;
    v2) VERSION="2.0.0"; OUT_DIR="$REPO_ROOT/out/hil-update/v2" ;;
    *) echo "Usage: $0 [v1|v2]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Usage: $0 [v1|v2]" >&2; exit 2; }

export ZEPHYR_BASE="${ZEPHYR_BASE:-$HOME/zephyrproject/zephyr}"
export ZEPHYR_SDK_INSTALL_DIR="${ZEPHYR_SDK_INSTALL_DIR:-$HOME/zephyr-sdk-1.0.1}"
export PATH="$REPO_ROOT/.venv/bin:$PATH"

command -v python >/dev/null || { echo "Error: python not found." >&2; exit 1; }
command -v imgtool >/dev/null || { echo "Error: imgtool not found in .venv." >&2; exit 1; }
[[ -f "$SIGNING_KEY" ]] || {
    echo "Error: dev signing key missing at $SIGNING_KEY (see docs/hil/RUNBOOK.md)." >&2
    exit 1
}
[[ -x "$WEST" ]] || { echo "Error: west not found at $WEST (set HIL_WEST)." >&2; exit 1; }

python "$REPO_ROOT/scripts/hil/validate_layout.py" --self-test >/dev/null
echo "layout validator self-test: OK"

python - "$MANIFEST" "$ZEPHYR_BASE" <<'PY'
import subprocess, sys, yaml

manifest_path, zephyr_base = sys.argv[1], sys.argv[2]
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

APP_ARGS=("-Dapp_m7_HIL_BUILD_VERSION=$VERSION" "-Dapp_m7_HIL_BUILD_ID=$BUILD_ID")
if [[ $# -eq 1 ]]; then
    APP_ARGS+=("-Dapp_m7_CONFIG_MCUBOOT_IMGTOOL_SIGN_VERSION=\"$VERSION\"")
fi

# Note: imgtool's ECDSA P-256 signer (Python cryptography) uses a random
# nonce, so the signature TLV differs per build. Reproducibility is checked
# on the unsigned ELF/BIN; each signed image must independently verify.
BIN_HASHES=()
SIGNED_HASHES=()
for pass in 1 2; do
    BUILD_DIR="$WORK/build-$pass"
    echo "== pass $pass: pristine signed sysbuild =="
    "$WEST" build -p -b "$BOARD" --sysbuild -d "$BUILD_DIR" "$APP_DIR" -- \
        -DSB_CONFIG_BOOT_SIGNATURE_KEY_FILE="\"$SIGNING_KEY\"" \
        "${APP_ARGS[@]}" >&2

    SIGNED_BIN="$BUILD_DIR/app_m7/zephyr/zephyr.signed.bin"
    [[ -s "$SIGNED_BIN" ]] || { echo "Error: missing signed app binary." >&2; exit 1; }
    [[ -s "$BUILD_DIR/mcuboot/zephyr/zephyr.bin" ]] || {
        echo "Error: missing MCUboot binary." >&2; exit 1
    }

    imgtool verify -k "$PUBLIC_KEY" "$SIGNED_BIN" >/dev/null
    if [[ $# -eq 1 ]]; then
        python "$SCRIPT_DIR/validate_update_image.py" "$SIGNED_BIN" "$VERSION" "$BUILD_ID" > "$BUILD_DIR/update-image.json"
    fi
    BIN_HASHES+=("$(sha256sum "$BUILD_DIR/app_m7/zephyr/zephyr.bin" | awk '{print $1}')")
    SIGNED_HASHES+=("$(sha256sum "$SIGNED_BIN" | awk '{print $1}')")
done

if [[ "${BIN_HASHES[0]}" != "${BIN_HASHES[1]}" ]]; then
    echo "FAIL: non-reproducible flash payload: ${BIN_HASHES[0]} vs ${BIN_HASHES[1]}" >&2
    exit 1
fi
echo "reproducible flash payload: ${BIN_HASHES[0]}"
echo "both signed images verified (random-nonce ECDSA signatures differ by design)"

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
cp "$WORK/build-1/app_m7/zephyr/zephyr."{elf,map,hex,signed.bin,stat} "$OUT_DIR/"
cp "$WORK/build-1/mcuboot/zephyr/zephyr.bin" "$OUT_DIR/mcuboot-zephyr.bin"
cp "$WORK/build-1/mcuboot/zephyr/zephyr.elf" "$OUT_DIR/mcuboot-zephyr.elf"
mv "$OUT_DIR/zephyr.signed.bin" "$OUT_DIR/app_m7-zephyr.signed.bin"
if [[ $# -eq 1 ]]; then
    cp "$WORK/build-1/update-image.json" "$OUT_DIR/update-image.json"
fi

python "$REPO_ROOT/scripts/hil/validate_layout.py" \
    --dtsi "$DTSI" --image "$OUT_DIR/app_m7-zephyr.signed.bin" > "$OUT_DIR/layout-report.json"

python - "$MANIFEST" "$OUT_DIR" "$BOARD" "$VERSION" "$BUILD_ID" \
    "$ZEPHYR_SDK_INSTALL_DIR/gnu/arm-zephyr-eabi/bin/arm-zephyr-eabi-size" \
    "${SIGNED_HASHES[0]}" "${SIGNED_HASHES[1]}" <<'PY'
import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

manifest_path, out_dir, board, version, build_id, size_tool, sig0, sig1 = sys.argv[1:]
out = Path(out_dir)
size_text = subprocess.check_output([size_tool, str(out / "zephyr.elf")], text=True)
(out / "size-summary.txt").write_text(size_text)

artifacts = {}
for path in sorted(out.iterdir()):
    if path.name in {"smoke-report.json", "SHA256SUMS"}:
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
    "signed": True,
    "signature_algorithm": "ECDSA P-256",
    "signature_nonce": "random (cryptography default); signed hashes differ per build",
    "signed_image_sha256": [sig0, sig1],
    "clean_builds": 2,
    "reproducible": True,
    "artifacts": artifacts,
}
(out / "smoke-report.json").write_text(json.dumps(report, indent=2) + "\n")

with (out / "SHA256SUMS").open("w") as f:
    for name, info in artifacts.items():
        f.write(f"{info['sha256']}  {name}\n")

print(size_text, end="")
print(f"artifacts + smoke-report.json written to {out}")
PY
