# H01 physical validation status

## Passing run — December 16, 2026

**PASS — the Day 09 physical acceptance gate is met.** After guarded
provisioning on the NUCLEO-H755ZI-Q, H01 observed a fresh session response
from CM7 firmware `0.2.0-dev` (build `c0b3e16834c3`) with MCUboot `v2.5.0`
and a passing startup self-test. Bootloader and signed primary image readback
matched the exact reference artifact hashes. All six referenced archive files
matched their recorded hashes.

- Local run: `20261216T135639.908298Z-d1a0d970`, case `H01`.
- HIL runner revision: `e3d12e3`; firmware smoke report source revision: `850bd5b`.
- Keep the local `record.json`, raw `uart.log`, reference artifacts, and
  provisioning report `out/hil-flash.json`. These are not committed.
- Scope: one pre-provisioned CM7 boot after reset. This does not demonstrate
  a power cycle, firmware update, rollback behavior, or CM4 gating.

## Earlier attempt — December 16, 2026

**ERROR — no valid session observation.** The first
integrated H01 attempt reset the bench board and captured MCUboot v2.5.0 and
the Day 06 CM7 build `6d8b5777a3a9`. The app reported a passing startup self-test,
but the older firmware did not complete the session challenge. The adapter
timed out, emitted no valid observation, and did not reach flash readback.
No flash was erased or programmed in this attempt.

- Local run: `20261216T134457.721617Z-84913b3a`, case `H01`.
- Local artifacts: `record.json`, `uart.log`, and `stderr.txt` in the run's
  `H01` directory; the raw run archive is git-ignored.
- The old firmware banner was not counted as passing evidence. The successful
  retry above followed provisioning of the session-capable build; see the
  [runbook](RUNBOOK.md) for reproduction steps.