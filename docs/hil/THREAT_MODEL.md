# HIL threat model and assurance boundaries

[Project threat model](../THREAT_MODEL.md) · [Baseline](BASELINE.md) · [Observation contract](OBSERVATION_CONTRACT.md)

Extends the host-only threat model with the physical execution lane. The existing
model stays authoritative for simulator and verifier lanes; this document adds
what changes when a real board, a debug probe, and a power domain enter the
experiment. Proposed for PR 01 Day 02; gates Day 03 and all hardware PRs.

## 01 / Assets and invariants

| Asset | Intended invariant | Physical evidence lane |
|---|---|---|
| Signing-key identity | Only images authorized by the pinned key are accepted | Board-side rejection observations (H03/H04) plus host preflight |
| Firmware integrity | Changes to authenticated bytes are detected before execution | Staged/readback hashes compared to corpus inputs; no unauthorized app run observed |
| Version / downgrade policy | Older signed images obey the configured policy | H10/H11 same-input comparison under both profiles |
| Boot metadata | Update state stays consistent across interruption | Seeded reset campaigns (H18–H21); final state observed, never inferred |
| Recoverability | Interrupted updates converge to a documented safe state | Golden-image restore procedure, exercised before first write and after campaigns |
| Evidence integrity | Reviewer can tie results to inputs, board, and configuration | Signed run records binding board serial alias, firmware hashes, tool revisions |

## 02 / Adversary classes (kept separate)

### A. Image attacker — untrusted update bytes

Capabilities: supply arbitrary bytes as a candidate image — corrupted payload,
wrong key, malformed metadata, oversized slot, truncated TLV area. Cannot touch
the device, the probe, or the host.

Boundary: every candidate crosses exactly one verification decision, either on
the host (imgtool preflight) or on the device (MCUboot validation). HIL cases
must record *which* side refused; host refusal and device refusal are different
results (H05/H06 explicitly separate them).

### B. Compromised application — post-boot misbehavior

Capabilities: after a successful boot, an authorized-but-faulty application may
hang, corrupt its own data, or fail self-test. It is still authenticated code;
the guarantee sought is about *recovery*, not rejection.

Boundary: health confirmation is an explicit app decision made against declared
criteria, never inferred from a banner alone. An unconfirmed reset must revert
to the previous confirmed image (H08); a confirmed image must persist (H09).

### C. Debugger / probe access (SWD)

Capabilities: an attacker with physical SWD access can read or write flash,
halt cores, and modify state. The lab itself uses this access for bring-up and
recovery, so the *tooling path* and the *adversary path* are identical.

Boundary and policy: this lane assumes **RDP level 0** throughout. BootLab-HIL
never claims resistance to a debugger: absence-of-execution claims (e.g. "invalid
M4 never ran") are bounded observations during the experiment, not device
properties. Debug recovery stays enabled by policy; RDP level 2 is never set.
Guarded scripts must match the allowlisted probe serial before any write, so
the harness cannot accidentally program an unintended board.

### D. Physical fault — reset and power interruption

Capabilities: reset the MCU, or cut and restore board power, at arbitrary points
during an update. Distinguish three evidence levels, never conflate them:

1. **Reset** — observed via reset cause and boot count.
2. **Commanded power switch** — the harness *requested* a cut; rail state unverified.
3. **Measured power loss** — independent rail observation confirms voltage dropped.

Only level 3 supports power-loss claims. Level 2 alone is recorded as commanded,
not measured. A switch command, a simulator fault index, and a power cut are
three different things (PR 07 gate).

Out of scope: clock/voltage glitching, laser/EM fault injection, invasive
probing, side channels, production provisioning, and transport/OTA
authentication. The HIL transport remains a local update demonstration, not an
end-to-end OTA security claim (PR 04 gate).

## 03 / Trust assumptions

- Host harness, compiler, signing tools, and local filesystem are trusted for
  the recorded experiment (unchanged from the host model).
- Development keys are lab-only; the real signer private key is never on the
  bench machine or the board. Public verification key is provisioned separately.
- The board's option bytes, as read out on Day 03, are part of the experiment
  record. Any deviation from the recorded configuration invalidates prior runs
  until re-baselined.
- For absence-of-execution claims, silence is insufficient: combine boot state
  with bounded independent observation (campaign acceptance rule).

## 04 / Verdict semantics mapping

The strict HIL oracle (PASS / FAIL / ERROR / NOT_EXECUTED / NOT_REACHED) is
defined in the [observation contract](OBSERVATION_CONTRACT.md) and maps onto the
existing report contract in PR 03. Until then, host and simulator verdicts remain
the only verdicts produced by this repository.
