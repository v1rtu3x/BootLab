# BootLab — Secure boot & OTA update assurance

**See how an update is checked, installed, interrupted, and investigated.**

A reproducible lab for engineers reviewing secure-boot and update behavior around MCUboot: 35 scenario definitions, two execution backends, and evidence you can inspect. Six direct simulator cases inject signed corpus bytes into modeled flash; the remaining simulator proxies use upstream fixtures.

<picture>
  <source media="(max-width: 640px) and (prefers-reduced-motion: reduce) and (prefers-color-scheme: light)" srcset="assets/animations/header-light-mobile.png">
  <source media="(max-width: 640px) and (prefers-reduced-motion: reduce)" srcset="assets/animations/header-dark-mobile.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: light)" srcset="assets/animations/header-light.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/animations/header-dark.png">
  <source media="(max-width: 640px) and (prefers-color-scheme: light)" srcset="assets/animations/header-light-mobile.gif">
  <source media="(max-width: 640px)" srcset="assets/animations/header-dark-mobile.gif">
  <source media="(prefers-color-scheme: light)" srcset="assets/animations/header-light.gif">
  <img src="assets/animations/header-dark.gif" alt="BootLab: 35 scenario definitions connect image verification, update recovery, and inspectable evidence." width="960">
</picture>

The poster is illustrative coverage, not a live test result. The [visual walkthrough](WALKTHROUGH.md) contains the educational animations and scenario explanations; [editable visual sources](source/render_bootlab.py) remain in the repository.

<sub>Still image: [dark](assets/animations/header-dark.png) · [light](assets/animations/header-light.png)</sub>

[Quick start](#quick-start) · [Current release](https://github.com/v1rtu3x/BootLab/releases/tag/v0.1.0) · [Captured sample result](docs/examples/sample-direct-run-report.md) · [Test matrix](docs/TEST_MATRIX.md) · [Limitations](docs/LIMITATIONS.md) · [Documentation map](docs/README.md)

<sub>Apache-2.0 · Python 3.10+ · MCUboot simulator + imgtool · Dark/light visuals with reduced-motion PNGs.</sub>

## Quick start

From a clean checkout, initialize the pinned MCUboot source, apply the recorded BootLab patch, install the package and development tools, then run one direct image case:

```bash
git submodule update --init --recursive
./scripts/apply-mcuboot-patches.sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pip install ./vendor/mcuboot/scripts
bootlab validate-scenarios
bootlab build-corpus
bootlab run-scenario scenarios/D01_direct_authenticated_upgrade.yaml
```

The command records a run-scoped result for a modeled authenticated upgrade. For a captured result with input hashes, read the [sample direct-simulator report](docs/examples/sample-direct-run-report.md). For the complete workflow, use [reproducibility](docs/REPRODUCIBILITY.md) or the [Docker guide](docs/DOCKER.md).

## What the lab actually runs

| Path | What runs | Evidence boundary |
|---|---|---|
| Host verification | `imgtool_verify` invokes `imgtool verify` against generated images and selected keys | Host-tool acceptance and exit status; not a device boot result |
| Direct simulation | `bootlab_direct_image` injects declared corpus bytes into a modeled nrf52840 MCUboot layout | Input hashes, bootloader selection, version, and modeled final state; no application execution |
| Proxy simulation | Selected upstream MCUboot Rust tests run with their fixture images and requested Cargo features | Exact test identity and upstream assertions; YAML labels are not a direct state trace |
| Hardware testing | No board backend is used by this repository workflow | Physical flashing, application execution, and power-cut resistance are **not run** |

These paths do not establish production key custody, hardware glitch resistance, or a certification result. See the [limitations](docs/LIMITATIONS.md) and [threat model](docs/THREAT_MODEL.md).

## Evidence and release

The current public release is [BootLab v0.1.0](https://github.com/v1rtu3x/BootLab/releases/tag/v0.1.0). Its release assets include a [public verification bundle](https://github.com/v1rtu3x/BootLab/releases/download/v0.1.0/bootlab-v0.1.0-public-verification.tar.gz), a [sanitized sample bundle](https://github.com/v1rtu3x/BootLab/releases/download/v0.1.0/bootlab-v0.1.0-public-sample.tar.gz), and the [social-preview candidate](https://github.com/v1rtu3x/BootLab/releases/download/v0.1.0/social-preview.png).

For a local run, inspect `record.json`, both captured logs, the selected backend/test identity, and archived input hashes. Optional signing, verification, sanitized reporting, and export commands are documented in [reproducibility](docs/REPRODUCIBILITY.md). A signature authenticates record content; it does not independently validate the experiment.

## Choose the next document

| Goal | Document |
|---|---|
| Understand every scenario visually | [Visual walkthrough](WALKTHROUGH.md) |
| Reproduce the matrix and retain evidence | [Reproducibility](docs/REPRODUCIBILITY.md) |
| Find exact definitions and coverage notes | [Test matrix](docs/TEST_MATRIX.md) |
| Review setup, architecture, and investigation guides | [Documentation map](docs/README.md) |
| Understand the implementation | [Architecture and glossary](docs/ARCHITECTURE.md) |
| Diagnose a failed command | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Review attacker assumptions | [Threat model](docs/THREAT_MODEL.md) |
| Add or improve a scenario | [Contributing](CONTRIBUTING.md) |
| Inspect the local simulator extension | [Fault-injection notes](docs/FAULT_INJECTION.md) |
| Explore the visual source and gallery | [Renderer](source/render_bootlab.py) · [Gallery](preview.html) |

## Scope boundaries

| Boundary | Meaning |
|---|---|
| Simulator and host tooling | No production-board boot or physical power-cut assurance |
| Logical interruptions | Numeric fault indices are modeled flash-operation boundaries, not measured physical events |
| Development keys | Production provisioning, key custody, and persistent revocation are outside the lab |
| Zephyr lane | The optional example app and its unresolved native-simulator flash-layout issue are not release gates |
| Standards mappings | Illustrative engineering context, not certification or a compliance assessment |

BootLab is licensed under [Apache-2.0](LICENSE). The vendored [MCUboot design](vendor/mcuboot/docs/design.md), [image-tool guide](vendor/mcuboot/docs/imgtool.md), and [simulator tests](vendor/mcuboot/sim/tests/core.rs) provide useful implementation context.
