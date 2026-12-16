# H01 physical validation status

**December 16, 2026: ERROR — physical acceptance remains open.** The first
integrated H01 attempt reset the bench board and captured MCUboot v2.5.0 and
the Day 06 CM7 build `6d8b5777a3a9`. The app reported a passing startup self-test,
but the older firmware did not complete the session challenge. The adapter
timed out, emitted no valid observation, and did not reach flash readback.
No flash was erased or programmed in this attempt.

- Local run: `20261216T134457.721617Z-84913b3a`, case `H01`.
- Local artifacts: `record.json`, `uart.log`, and `stderr.txt` in the run's
  `H01` directory; the raw run archive is git-ignored.
- To close the gate, follow the [runbook](RUNBOOK.md) to approve and provision
  the signed session-capable build, retain those exact build artifacts, and
  rerun H01. Do not count the old firmware banner or an infrastructure error
  as passing evidence.