#!/usr/bin/env bash
# Create the git-ignored local HIL configuration and development key
# directories for a bench. Safe to re-run; refuses to overwrite an existing
# local config. Generates only development keys — never a real signer.
#
# Usage:
#   ./scripts/hil/init-dev-keys.sh <stlink-serial> [serial-port]
#
# Example:
#   ./scripts/hil/init-dev-keys.sh 004B00373335510135383531 /dev/ttyACM0

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
CONFIG_DIR="$REPO_ROOT/config"
LOCAL_CONFIG="$CONFIG_DIR/hil.local.yaml"
TEMPLATE="$CONFIG_DIR/hil.board.yaml.example"

if [[ $# -lt 1 ]]; then
    echo "Error: probe serial required." >&2
    echo "Usage: $0 <stlink-serial> [serial-port]" >&2
    exit 1
fi

PROBE_SERIAL="$1"
SERIAL_PORT="${2:-/dev/ttyACM0}"

if [[ -f "$LOCAL_CONFIG" ]]; then
    echo "Error: $LOCAL_CONFIG already exists; refusing to overwrite." >&2
    echo "Edit it manually or remove it first." >&2
    exit 1
fi

mkdir -p "$CONFIG_DIR"

# Derive the local config from the committed template so field drift between
# template and local file is caught by inspection.
sed -e "s|REPLACE-WITH-STLINK-SERIAL|$PROBE_SERIAL|" \
    -e "s|\"/dev/ttyACM0\"|\"$SERIAL_PORT\"|" \
    "$TEMPLATE" > "$LOCAL_CONFIG"

# Development key directories: signing keys (ECDSA P-256 dev pair for image
# signing experiments) and evidence signer (Ed25519, per existing evidence
# tooling). Directories only; key generation is explicit and reviewed.
mkdir -p "$REPO_ROOT/keys/hil/signing" "$REPO_ROOT/keys/hil/evidence"

chmod 700 "$REPO_ROOT/keys/hil" "$REPO_ROOT/keys/hil/signing" \
         "$REPO_ROOT/keys/hil/evidence"

echo "Created $LOCAL_CONFIG (git-ignored) with probe $PROBE_SERIAL."
echo "Created empty dev-key directories under keys/hil/ (git-ignored)."
echo "Generate keys explicitly when PR 02/03 requires them; keep modes 600."
