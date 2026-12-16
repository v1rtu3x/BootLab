# HIL backend and observation contract

[Threat model](THREAT_MODEL.md) · [ADRs](DECISIONS.md) · [HIL guide](../../../BootLab-HIL_Implementation_Guide.md)

The contract between the BootLab harness and the physical board. Every H-series
scenario result is derived exclusively from observations defined here; anything
not observable through this contract cannot produce a PASS. Proposed in PR 01
Day 02; implemented by the `stm32_hil` backend in PR 03.

## 01 / Execution path

Scenario YAML → Pydantic validation → HIL adapter (`stm32_hil.py`) → board
lease → guarded transport (probe + UART) → MCUboot + signed app(s) → structured
events → strict oracle → run-scoped evidence → Ed25519 signature (PR 08).

The adapter preserves existing backend semantics: a HIL scenario is selected by
its `backend` field, and the oracle verdict flows into the same `record.json`
report contract as host and simulator lanes.

## 02 / Inputs and digests

Every case declares its inputs before execution:

- **Candidate image** — corpus path, signed with the pinned development key;
  SHA-256 recorded at staging time.
- **Primary (golden) image** — same treatment; the hash the device *should* run
  is recorded before any write.
- **Configuration** — profile ID, update mode, downgrade policy, expected
  version/security counter values.
- **Expectation** — declared, separate from observation: expected booted
  identity/version, expected final slot selection, expected rejection side
  (host or device).

The adapter records staged and readback digests; a case cannot PASS if the
bytes read back from the board do not match the bytes staged, regardless of
runtime behavior.

## 03 / Board events

Structured events captured from the device, each with a host timestamp and a
fresh session ID created at case start:

| Event | Source | Required for |
|---|---|---|
| Boot marker / banner | UART | Identity: firmware build ID, version, self-test status |
| Reset cause + boot count | MCUboot log / bootutil state | Interruption cases (H18–H21), trial/confirm |
| Staging acknowledgement | Update API / serial transport | H02+; proves the device saw the candidate |
| Explicit rejection notice | MCUboot log | H03–H07; distinguishes device refusal from host refusal |
| Confirmation record | Bootutil trailer readback or state query | H09, H12 |

Raw UART is archived in full per case. Parsing errors, wrong session ID,
missing boot marker, or unexpected process exit make the observation
**invalid** — the case is ERROR, not FAIL and not PASS.

## 04 / Verdict taxonomy

| Verdict | Meaning | Release effect |
|---|---|---|
| PASS | Required behavior observed through valid events | Counts toward release |
| FAIL | Observed violation of the declared expectation | Blocks release |
| ERROR | Infrastructure or measurement failure (bad event, timeout, lease loss, tooling fault) | Blocks release of that case; never counted as security rejection |
| NOT_EXECUTED | Case unavailable or intentionally excluded (e.g. no trusted counter backend) | Visible in report; mandatory cases block, optional cases stay visible |
| NOT_REACHED | Requested interruption not observed (trigger never fired) | Never a PASS; rerun or downgrade coverage |

Negative execution errors **never** count as security rejection: a timeout or
crash of the harness proves nothing about the device. Timeout values are taken
from measured baseline and recorded per run.

## 05 / Recovery semantics

- **Golden restore**: every destructive or risky case starts from the recorded
  golden primary image and ends by restoring it, with readback verification.
- **Trial window**: after an unconfirmed update, a reset must boot the previous
  confirmed image; the observation is the old identity, not an assumption.
- **Confirm persistence**: after explicit confirmation, a reset must boot the
  new image; the confirmation record is part of the observation.
- **Blocked recovery**: if restore cannot be verified, the board is quarantined
  (removed from the allowlist) until manually re-baselined. No further writes.
- **Counter semantics**: a flash-backed security counter is *experimental*, not
  tamper-resistant; its cases stay labeled as such and can never produce a
  hardware-backed claim (PR 05 gate).

## 06 / Backward compatibility

Until PR 03 lands, no scenario may reference the `stm32_hil` backend. The
contract above is binding for H-series definitions created in PR 03+; existing
P/S/D/F/A/V/K scenarios are unchanged and their verdicts keep their current
meaning.

## 07 / Day 08 boot observation protocol

The Day 08 `stm32_hil` dispatch is Linux-only and available through explicit
`run-scenario --enable-hil`; matrix and comparison commands do not touch the
board. It accepts only `boot` on a pre-provisioned CM7 board with the
`stm32_h755_cm7_baseline` profile. The adapter issues an NRST reset, not a flash
write, and waits for the MCUboot banner, app banner, and startup self-test.

After startup, the host sends `HIL_SESSION <32 lowercase hex digits>\n` with a
new random session ID. The app responds with `HIL_OBSERVATION`, echoing that
ID and reporting its name, version, build ID, self-test status and Zephyr
HWINFO reset bitmask. The adapter rejects responses received before the request,
incomplete or inconsistent frames, and responses from another session. This
is a freshness check for buffered UART output, not device attestation. The
bitmask is not a verified reset cause or boot counter; MCUboot and the SoC
may affect which flags are visible to the application.

## 08 / Day 09 H01 verdict and evidence

H01 requires the declared app version, the build ID from the local smoke
report, the expected app and bootloader identities, a passing self-test, and
matching bootloader and primary-image readback hashes. H01 compares exactly
the reference image lengths; it does not assert anything about the rest of the
flash or about an update. The adapter asks for reset and flash readback, never
erase or programming. Provisioning is a separate operator step.

The CLI archives `record.json`, byte-exact `uart.log`, diagnostics, the reference
binaries, the smoke report and the firmware manifest under `evidence/runs/`.
Reference artifact hashes are checked before the adapter runs; readback hashes
are measured under the same board lease. The physical MCUboot pin is recorded
separately from the host simulator pin. Wrong observed identity, a failing
self-test, or a readback mismatch is `FAIL`. Invalid observations and transport
errors are `ERROR`. Missing build output or an absent probe before execution is
`NOT_EXECUTED`. `NOT_REACHED` is reserved for future interruption cases and
cannot be produced by H01. Only `PASS` exits successfully.

Day 06 firmware cannot answer the session request. Follow the runbook to
provision a session-capable signed build before claiming a passing physical H01.
