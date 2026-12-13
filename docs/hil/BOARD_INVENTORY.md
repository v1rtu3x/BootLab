# HIL board inventory and recovery prerequisites

[Baseline](BASELINE.md) · [HIL guide](../../../BootLab-HIL_Implementation_Guide.md)

Recorded Day 01 of PR 01 (hil/01-foundation). Discovery was **read-only** — no
flash writes, option-byte changes, or debug-session state changes were performed.
Fields marked **OPERATOR** must be confirmed on the bench before Day 03's
provisioning runbook and any later programming step.

## Host and USB discovery (observed)

| Item | Observed value |
|---|---|
| Host OS | Linux 7.0.13+parrot7-amd64 (Parrot 7.0.13-1parrot1), x86_64 |
| Debug probe | ST-LINK-V3 (on-board, NUCLEO-H755ZI-Q) |
| USB ID | `0483:374e` STMicroelectronics STLINK-V3, Bus 002 Device 007 |
| Probe serial (USB iSerial) | `004B00373335510135383531` |
| Virtual COM port | `/dev/ttyACM0` (ST-LINK VCP) |
| Probe firmware | ST-LINK V3J17 (observed via `st-info --probe`, Day 03) |
| Board revision (silkscreen) | **OPERATOR** — not read on Day 06 (visual check deferred) |
| Jumper positions | Factory default jumpers (confirmed by operator, Day 06) |
| MCU | STM32H755ZIT6 — confirmed by probe: chipid `0x450`, dev-type `STM32H74x_H75x`, 2 MiB flash (131072-byte pages), 128 KiB SRAM (observed via `st-info --probe`, Day 03) |

## Tooling gaps (install before Day 03)

- `STM32_Programmer_CLI` (STM32CubeProgrammer) — required for probe firmware
  readout, device ID capture, option-byte readout, and guarded flash scripts.
- `stlink` tools (`st-info`, `st-flash`) and/or OpenOCD as fallback/verification.
- Zephyr SDK + `west` (pinned in PR 02).

## Power and connection notes (OPERATOR checklist)

- Confirm board powered via USB ST-LINK (default jumpers) — record jumper
  positions (JP1–JP6) and whether an external supply is used.
- Record USB port/cable used; the fault-campaign work in PR 07 requires a
  stable, non-hubbed port.
- Verify no USB/debug backfeed path exists if external power is later used
  (PR 07 Day 20 qualification).

## Option-byte readout procedure (to execute in Day 03, read-only)

1. Install STM32CubeProgrammer; connect in hot-plug mode:
   `STM32_Programmer_CLI -c port=SWD mode=HOTPLUG`
2. Read device ID, revision, and option bytes; archive raw output under
   `evidence/` for the run.
3. Confirm RDP level is **AA (level 0)** before any provisioning. Never set
   RDP level 2; this lab keeps debug recovery available by policy.

## Recovery prerequisites (OPERATOR checklist)

- Golden recovery image (signed known-good M7 app) to be built in PR 02 Day 06.
- Recovery path documented before first write: ST-LINK full-chip erase +
  reflash of golden image via STM32CubeProgrammer.
- Board allowlist: scripts must match probe serial `004B00373335510135383531`
  (or an explicitly configured replacement) before any write.

## Day 01 status

Board uniquely identified by USB serial; no writes performed. Tooling
installation and option-byte readout are Day 03 work and are **NOT_EXECUTED**
as of this record.
