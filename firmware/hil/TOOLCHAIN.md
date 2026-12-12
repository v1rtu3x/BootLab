# HIL firmware build environment

[Manifest pins](manifest.lock.yaml) · [ADR-001](../../docs/hil/DECISIONS.md)

Reproducible build environment for the HIL CM7 boot application. Verified on
the capture host on Day 04; build artifacts and their SHA-256 digests are
produced by `scripts/hil/build_smoke.sh`.

## Prerequisites

- West (`v1.5.0`), CMake, Ninja, Python 3.13.5.
- Zephyr SDK `1.0.1` at `ZEPHYR_SDK_INSTALL_DIR` (`arm-zephyr-eabi-gcc 14.3.0`).
- Zephyr workspace (`ZEPHYR_BASE`) with `bootloader/mcuboot` at
  `725d63c9d5bc1bb572d802e7a768daf504186daf` (clean upstream `v2.5.0`;
  note `west.yml` lists the Zephyr fork `40b6c74e…`, so run `west status`
  before sysbuild) and Zephyr at `f1dfa6a2a05b8b6f08405ab63a87a75ed78b9d04`
  (`v4.5.0-7664-gf1dfa6a2a05`).
- `imgtool` 2.5.0 from `./vendor/mcuboot/scripts` (already installed in `.venv`).

```bash
export ZEPHYR_BASE=~/zephyrproject/zephyr
export ZEPHYR_SDK_INSTALL_DIR=~/zephyr-sdk-1.0.1
source .venv/bin/activate
./scripts/hil/build_smoke.sh
```

`build_smoke.sh` performs a pristine `west build` into a temporary build
directory, verifies the output ELF, `.map`, `.hex`, and `.bin`, writes a
SHA-256 manifest, and archives a size summary. A missing toolchain or dirty
upstream tree is reported explicitly, never silently ignored.

## Revisions and provenance

Two MCUboot revisions are in play on purpose:

- **Simulator lane:** BootLab `vendor/mcuboot` (`229068b6…`), upstream main
  with the applied fault-campaign patch.
- **Firmware lane:** the workspace's `bootloader/mcuboot` (`725d63c9…`, clean
  upstream `v2.5.0`; `west.yml` nominally lists the Zephyr fork `40b6c74e…`).
  Any behavior difference between lanes is part of the experiment record.

## Licensing

Zephyr, MCUboot, and imgtool are Apache-2.0. The Zephyr SDK GNU toolchain is
GPLv3 with the GCC Runtime Library Exception; it is used as a build tool and
is not linked into BootLab's own source. Generated build outputs are not
committed to the repository.
