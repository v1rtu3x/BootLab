# HIL physical baseline — Day 06 evidence

[Flash layout](../../firmware/hil/FLASH_LAYOUT.md) · [Runbook](RUNBOOK.md) · [Boot log](logs/day06-boot.log)

**Status: PASS on the physical board.** The signed CM7 baseline image was
flashed, read back byte-for-byte, and booted cleanly across three hardware
resets. No security claim beyond the recorded configuration is made.

## Configuration

| Item | Recorded value |
|---|---|
| Board | NUCLEO-H755ZI-Q (chipid `0x450`, STM32H74x_H75x), factory default jumpers |
| Probe | ST-LINK-V3, firmware V3J17, serial `004B00373335510135383531` |
| Option bytes | RDP `0xAA` (level 0) confirmed before programming |
| Zephyr | `f1dfa6a2a05b8b6f08405ab63a87a75ed78b9d04` |
| MCUboot (board build) | `725d63c9d5bc1bb572d802e7a768daf504186daf` (`v2.5.0`) |
| Layout | 2-sector boot @ `0x08000000`, 4-sector slot0 @ `0x08040000` (bank 1), 4-sector slot1 @ `0x08100000` + 1-sector scratch (bank 2) |
| Bootloader size | 32,912 bytes |
| Signed app size | 25,536 bytes (payload SHA-256 `508530950d5410a4b081fdd8fa65b15ec5f1dbe5f81479ff8ec07dc8aed2594b`) |
| Verification | `imgtool verify` OK against `firmware/hil/keys/ecdsa-p256-dev-public.pem` |
| Build ID (app) | `6d8b5777a3a9` |

## Observed boot path

Each hardware reset (`st-flash --connect-under-reset reset`, i.e. NRST — not
a full power-cycle) produced the same UART sequence on `/dev/ttyACM0`:

```text
*** Booting MCUboot v2.5.0 ***
*** Booting Zephyr OS build v4.5.0-7664-gf1dfa6a2a05b ***
HIL_BANNER name=bootlab-hil-m7 version=0.2.0-dev build=6d8b5777a3a9
HIL_SELF_TEST status=pass
```

3 of 3 cycles observed. Raw output is retained in [logs/day06-boot.log](logs/day06-boot.log).

## Issues found by physical execution (fixed during Day 06)

1. **`build=unknown` on first boot:** sysbuild did not forward `-DHIL_BUILD_ID`
   to the child app image. Fixed by resolving the git short SHA directly in
   `app_m7/CMakeLists.txt` when not explicitly provided.
2. **`HIL_SELF_TEST status=fail` on first boot:** the Day 04 self-test checked
   `CONFIG_MAIN_STACK_SIZE >= 2048`, while the board default was 1024. Fixed by
   setting `CONFIG_MAIN_STACK_SIZE=2048` in `prj.conf`.
3. **Readback hash mismatch on word-unaligned signed image:** the signed `.bin`
   was 25,523 bytes; `st-flash write` pads the final flash word with `0x00`.
   `flash_guarded.py` now compares the exact payload prefix and asserts any
   trailing padding bytes are zero.
4. **Hot-plug connect failure:** the H755 required `--connect-under-reset`
   once running firmware was present. Added to all `st-flash` calls.

## CM4 hold strategy

The CM4 core is never released: no dual-image configuration is built, and the
M7 baseline app does not enable or release the CM4 reset. Only M7 boot output
was observed on UART. This is a bounded observation during the test, not a
device-level proof of CM4 gating — explicit CM4 startup control is verified in
PR 06 (ADR-005).

## Recovery evidence

- Golden restore via erase + reprogram + readback was exercised twice on
  2026-12-13 (initial flash and post-fix reflash); both verified by SHA-256.
- Full-chip mass erase + option-byte diff per `RUNBOOK.md` §06 was not needed
  (no option bytes were modified; `slot1` and `scratch` were untouched).
- True power-cycle cold starts (as opposed to NRST hardware resets) remain
  deferred until a qualified power switch exists (PR 07 Day 20); no power-loss
  claim is made here.
