# Day 10 — Signed CM7 update corpus

Build in the pinned HIL environment described in the
[firmware toolchain guide](../../firmware/hil/TOOLCHAIN.md):

```bash
./scripts/hil/build_smoke.sh v1
./scripts/hil/build_smoke.sh v2
```

These commands only build on the host. The v1 baseline and v2 candidate are
stored separately under `out/hil-update/v1` and `out/hil-update/v2`. They leave
the existing H01 `out/hil-m7` artifacts untouched. Both use the same isolated
HIL development signer and each signed output is verified with its public key.

The firmware version is set both in the MCUboot header and in the app identity
reported over UART. Each build checks the 1 KiB header and the 512 KiB slot
geometry, applies the conservative 128 KiB signed-image limit, and records
the 32-byte programming granularity separately from the signed byte count.
`update-image.json` records the resulting version, geometry, and digest. The
payload string checks are host checks, not substitutes for a runtime observation.

## H02 — trusted trial upgrade

After the [runbook's pre-write checklist](RUNBOOK.md) and explicit approval,
provision **v1 only** as a separate operator step. Run from the repository root
with the project environment active:

```bash
python scripts/hil/flash_guarded.py --enable-hil --baseline h02-v1 --dry-run
python scripts/hil/flash_guarded.py --enable-hil --baseline h02-v1 --out out/hil-update/provision.json
python scripts/hil/run_h02.py --enable-hil --approve-secondary-write
```

The runner holds a single board lease, checks the v1 bootloader and primary
digests and runtime identity, verifies the candidate signature, and erases and
stages v2 only in the secondary slot via ST-LINK. After verifying that readback
and observing v1 again, it requests a test swap through the application's
session-bound UART command (`boot_request_upgrade(BOOT_UPGRADE_TEST)`). This is
a local bench interface, not an authenticated update transport. The session
prevents stale acknowledgements, not access by a party with UART control.

PASS requires an acknowledged trial, observed v2 build and version, matching
primary readback, then observed v1 and matching original primary readback
after another reset, without confirming v2. The runner retains `h02.json`, raw
UART, and reference images under the printed `evidence/runs/.../H02` directory.
After an error once staging begins, stop and verify recovery per the runbook
before using the board again. Do not use golden provisioning to write v2 into
the primary slot and count that as an update.

## Physical result — December 17, 2026

**H02 PASS.** On the NUCLEO-H755ZI-Q, the first run
`20261217T125109.253790Z-6624d1df` verified v1 and wrote and verified v2 in the
secondary slot, but rejected a duplicate bootloader preamble before requesting
an upgrade. The passing retry `20261217T125208.306191Z-60454036` used the
already-staged trial mode: it reverified both slots before issuing the trial
request, without another host erase or program. The board booted v2.0.0
with a passing self-test and exact v2 primary readback. A subsequent reset
restored v1.0.0 with a passing self-test and exact original primary readback.
The board was left on v1; the secondary slot was not claimed erased or clean.

This demonstrates the local trusted trial upgrade and baseline restoration,
not permanent confirmation, rejection coverage, or power-cut behavior.