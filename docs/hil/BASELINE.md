# HIL baseline and scope

[Project overview](../../README.md) · [Test matrix](../TEST_MATRIX.md) · [Limitations](../LIMITATIONS.md)

Recorded at the start of PR 01 (hil/01-foundation), Day 01. This document captures
the exact revision BootLab-HIL builds on and the scope the host-only baseline
establishes. No physical execution is claimed here.

## Baseline revision

| Item | Value |
|---|---|
| BootLab tag | `v0.1.0` (main is 1 commit ahead: `9cb942b`) |
| BootLab main SHA | `9cb942b34e9ba0a0c82c38ffd0286425fc13643d` |
| MCUboot submodule SHA | `229068b6d34688ddc7286c6d2056527b72f03cf4` |
| Submodule local state | `sim/src/image.rs` + `sim/tests/fault_campaign.rs` modified by the documented `vendor/mcuboot-patches/0001-fault-campaign-public-api.patch`; intentionally uncommitted |

## Toolchain versions (capture host)

| Tool | Version |
|---|---|
| Python | 3.13.5 (project venv `.venv`) |
| imgtool | 2.5.0 (installed from `./vendor/mcuboot/scripts`) |
| Cargo / Rust | 1.97.1 (c980f4866 2026-06-30) |
| Ruff | 0.17.3 |
| GCC | Debian 14.2.0-19 |
| OS | Linux 7.0.13+parrot7-amd64 (Parrot 7.0.13-1parrot1), x86_64 |

## Scenario matrix at baseline

- **35 scenario definitions** under `scenarios/`, validated by `bootlab validate-scenarios`.
- Backends: host `imgtool` verifier, direct MCUboot simulator (`bootlab_direct_image`),
  and proxy simulator (named upstream Cargo tests).
- **8 profiles** under `profiles/` covering swap/overwrite reference layouts,
  ECDSA P-256, RSA-2048, Ed25519, key rotation, and downgrade-policy variants.
- Fault campaigns: two-index sweep recording 64 configurations per index
  (128 configuration/index results); see [TEST_MATRIX.md](../TEST_MATRIX.md).

## Known limitations carried into HIL scope

- Simulator layout is the modeled **nRF52840** geometry; it must not be reused as
  the STM32H755 flash map (see the HIL implementation guide, hardware constraints).
- Proxy cases assert upstream fixture behavior only; they are not device claims.
- No physical execution backend exists yet; all current verdicts are host or
  simulator verdicts. H-series physical scenarios begin at H01 in later PRs.
- Verdict semantics (PASS / FAIL / ERROR / NOT_EXECUTED / NOT_REACHED) are defined
  by the HIL guide and must map onto the existing report contract in PR 03.

## Day 01 scope statement

Baseline logs are retained in [baseline-regression.log](baseline-regression.log)
(commit 2 of this day). Board inventory and recovery prerequisites are recorded in
[BOARD_INVENTORY.md](BOARD_INVENTORY.md) (commit 3). No hardware writes were
performed on Day 01.
