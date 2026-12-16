# HIL provisioning and recovery runbook

[Board inventory](BOARD_INVENTORY.md) · [Observation contract](OBSERVATION_CONTRACT.md) · [Threat model](THREAT_MODEL.md)

Operator procedures for the NUCLEO-H755ZI-Q bench. The governing rule: **no
destructive step runs without explicit operator approval at that step**, and
every write is preceded by discovery against the allowlist. If any check here
fails, stop; a board that cannot be uniquely identified or recovered is
quarantined, not reprogrammed.

## 01 / Classification of operations

| Class | Examples | Approval |
|---|---|---|
| Read-only | discovery, option-byte *readout*, UART listening, `st-info --probe` | none beyond running the command |
| Destructive-write | flash erase/program, option-byte *change*, mass erase | explicit operator approval, per occurrence |
| Never | RDP level 2, permanent option-byte locking, writes to a probe not on the allowlist | prohibited by policy |

## 02 / Bench setup and local configuration

1. Install tools: `openocd`, `stlink-tools` (apt); STM32CubeProgrammer for
   option-byte readout (Day 03 tooling note in the inventory).
2. Create the ignored local configuration and dev-key directories:

   ```bash
   ./scripts/hil/init-dev-keys.sh <stlink-serial> [serial-port]
   ```

3. Verify discovery sees exactly one allowlisted probe:

   ```bash
   .venv/bin/python scripts/hil/discover_board.py
   ```

   A report with zero probes, more than one probe, or
   `"allowlisted": false` blocks all subsequent steps.

### Day 07 / Board ownership

Install BootLab into the bench Python environment before using the standalone
flash and capture scripts. Both require `--enable-hil`, even for flash
preflight, because connecting under reset can affect a running board. For example:

```bash
.venv/bin/python scripts/hil/flash_guarded.py --enable-hil --dry-run
.venv/bin/python scripts/hil/capture_boot.py --enable-hil --out out/hil-boot.json
```

The scripts require exactly one authorized ST-LINK and resolve its discovered
UART against the configured serial ports. They pass the selected probe serial
to `st-flash` explicitly. `--port` on capture can narrow the UART selection,
but cannot override the allowlist. Tool paths, timeouts, and the fixed CM7
partition map are validated from the local configuration (see the template).

Both scripts take the same per-probe Linux lease under the current user's
`/tmp/bootlab-hil-<uid>` directory. A lock file left on disk is normal; the
kernel lock, not file existence, determines ownership. **Do not remove lock
files to clear a busy lease.** This coordinates BootLab processes running as
the same bench user. Close other serial monitors and do not run third-party
probe tools or use a second user account while the bench is leased. The lease
does not authorize erasing or programming: the pre-write checklist still applies.

Standalone captures are diagnostics, not H01 scenario verdicts. Nothing in
the default `bootlab` matrix accesses a board.

### Day 09 / H01 baseline

After building and separately provisioning the signed CM7 image (see §03–05),
run H01 explicitly from the repository root with the project environment active:

```bash
bootlab run-scenario --enable-hil scenarios/hil/H01_boot_baseline.yaml
```

Keep the same `out/hil-m7` artifacts used for provisioning. A fresh build can
change signed bytes even when the unsigned payload is reproducible. H01 does
not flash them; it expects the board to boot the corresponding build and the
readback to match. The archived record and log paths are printed after the run.

## 03 / Pre-write checklist (run before every destructive operation)

- [ ] Discovery report fresh (same session): one probe, serial matches
      `probe_allowlist` in `config/hil.local.yaml`.
- [ ] Board alias and configuration match the recorded baseline
      ([BOARD_INVENTORY.md](BOARD_INVENTORY.md)); jumpers unchanged.
- [ ] Option-byte readout archived for this session (first write of the day;
      see §05). RDP level confirmed AA (level 0).
- [ ] Golden primary image available with known SHA-256 (built in PR 02).
- [ ] Operator has read the recovery procedure §06 and approves this write.

## 04 / Option-byte backup (read-only, first write of each session)

```bash
STM32_Programmer_CLI -c port=SWD mode=HOTPLUG -rOB /tmp/hil-option-bytes.txt
STM32_Programmer_CLI -c port=SWD mode=HOTPLUG >> session-discovery.txt
```

Archive the outputs under `evidence/` for the run. The backup exists so an
accidental or malicious option-byte change is detectable by diff; it is not
itself a restore mechanism for all fields — some option bytes are
irreversible by design, which is why §01's never-class exists.

## 05 / Golden image and provisioning

Golden image = known-good signed M7 application built in PR 02 Day 06.
Provisioning a fresh board (or restoring golden state):

1. Pre-write checklist §03 green.
2. Program bootloader + golden primary with the guarded flash script from
   PR 02 Day 06 (probe-identity checked, writes restricted to declared
   regions, readback verified).
3. Cold start ×3: capture bootloader log and app banner each time
   ([observation contract](OBSERVATION_CONTRACT.md) §03).
4. Record staged and readback hashes in run evidence.

## 06 / Recovery procedure

For a board in an unknown or failed state:

1. Read-only discovery; confirm identity and RDP level 0. If RDP is not 0,
   stop and escalate — recovery assumptions no longer hold.
2. Mass erase via STM32CubeProgrammer or `st-flash erase` (destructive;
   requires §03 approval).
3. Re-provision golden image per §05.
4. Verify: three cold starts, expected banner, no unexpected state.
5. Diff option bytes against the §04 backup; investigate any change.
6. Log the incident in the run evidence with root cause before resuming tests.

If readback after a write does not match the staged image, or any recovery
step fails: **quarantine** — remove the board alias from active configs, mark
pending cases NOT_EXECUTED, and open a tracked issue. Do not retry writes
against an unverified board.

## 07 / What this runbook does not cover

OTA transport security, production provisioning, RDP escalation, and
power-interruption hardware qualification — each is a later PR with its own
gate (PR 04, PR 05/08, and PR 07 respectively).
