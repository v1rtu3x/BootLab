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

## Remaining Day 10 gate

The corpus does not stage, program, or request an update. H02 still needs a
supported staging path that exclusively targets the secondary slot, verifies
the staged bytes, and asks MCUboot for a trial upgrade. The H01 app currently
owns the ST-LINK UART receive callback for session observations; any supported
serial management integration must preserve that observation path or use a
separate transport. Do not use the golden provisioning script to write the
candidate into the primary slot and count that as an update.

Before marking Day 10 complete, observe v1 on hardware, stage and verify v2,
request a test upgrade, check the runtime build/version and selected image,
then verify restoration of the v1 baseline. Until then there is no H02 PASS.