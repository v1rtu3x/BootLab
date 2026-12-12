# HIL flash layout and update mode

[ADRs](../../docs/hil/DECISIONS.md) · [Board inventory](../../docs/hil/BOARD_INVENTORY.md)

Single-image update layout for NUCLEO-H755ZI-Q (CM7), defined in
`app_m7/boards/partitions.dtsi` and shared by the app and MCUboot overlays. Offsets are relative to the
flash base `0x08000000`. Every boundary is a multiple of the 128 KiB (0x20000)
erase sector; programming words are 32 bytes (0x20).

## Physical geometry

| Region | Start | Size | Sectors |
|---|---|---|---|
| Bank 1 | `0x08000000` | 1 MiB | 8 |
| Bank 2 | `0x08100000` | 1 MiB | 8 |
| Total | `0x08000000` | 2 MiB | 16 |

## Partition map

| Label | Offset | Absolute address | Size | Sectors |
|---|---|---|---|---|
| `boot` (MCUboot) | `0x000000` | `0x08000000` | 256 KiB | 0–1 (bank 1) |
| `slot0_partition` (primary) | `0x040000` | `0x08040000` | 512 KiB | 2–5 (bank 1) |
| `reserve-bank1` | `0x0C0000` | `0x080C0000` | 256 KiB | 6–7 (bank 1) |
| `slot1_partition` (secondary) | `0x100000` | `0x08100000` | 512 KiB | 8–11 (bank 2) |
| `scratch` | `0x180000` | `0x08180000` | 128 KiB | 12 (bank 2) |
| `reserve-bank2` | `0x1A0000` | `0x081A0000` | 384 KiB | 13–15 (bank 2) |

## Capacity and update mode

- **Mode:** reversible swap using scratch (1 scratch sector), inferred by
  Zephyr sysbuild from the partition table.
- **Trailer reserve:** 3 sectors (384 KiB) at the end of the primary slot
  (worst-case swap status for 4-sector images). Usable primary payload:
  **1 sector (128 KiB)**; the Day 05 signed image is 25,524 bytes (~20% of
  usable payload).
- **Header and vectors:** MCUboot header size is `0x400` (1 KiB); the app
  vector table executes at `0x08040000 + 0x400 = 0x08040400`, 1 KiB-aligned
  for Cortex-M7 VTOR.
- **Cross-bank placement:** the secondary slot and scratch live in bank 2
  while the primary slot lives in bank 1, so an update never erases the
  bank the running image executes from.
- **CM4:** held at reset; dual-image layout is a separate decision point
  (ADR-005, PR 06).
