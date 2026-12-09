# HIL architecture decisions and traceability

[Threat model](THREAT_MODEL.md) · [Observation contract](OBSERVATION_CONTRACT.md)

Architecture decision records for the physical lane. Each ADR states the
decision, its context, and what it commits us to. ADR-001 and ADR-002 are
decided here; ADR-003 and ADR-004 are framed now and get a `Decided` update
only after the PR 02 Day 05/06 feasibility evidence exists.

## ADR-001 — Zephyr as the first firmware integration

**Status:** Decided (PR 01 Day 02)

**Context:** The board needs a buildable, signable firmware with a maintained
MCUboot port. Candidates were Zephyr, Apache NuttX, and a bare-metal/STM32Cube
path.

**Decision:** Use Zephyr. Pin the manifest, SDK, and MCUboot revision in PR 02
Day 04; record the Zephyr-vendored MCUboot revision alongside BootLab's
simulator submodule revision, keeping both visible if they differ.

**Consequences:** `west`-based reproducible builds; MCUboot multi-image support
needed later for dual-core (PR 06) is first-class. Cost: toolchain size and a
second MCUboot source tree to track.

**Traceability:** Threat model §02-A (verification decision on device); contract
§02 (pinned configuration is part of recorded inputs).

## ADR-002 — Sector-aligned H755 flash layout derived from linker maps

**Status:** Decided (PR 01 Day 02, validated PR 02 Day 05)

**Context:** The simulator models nRF52840 geometry. The STM32H755 has 2 MiB
flash in two banks, 128 KiB erase sectors, 32-byte program words, and bank
semantics the nRF model does not have.

**Decision:** Derive the layout fresh from actual linker maps and MCUboot
trailer/scratch requirements. Never reuse the simulator layout. The guide's
candidate budget (2 sectors bootloader, four 2-sector slots, 1 scratch, 5
reserve) is only a capacity envelope, not an address map. Alignment,
executable addresses, bank access, trailer capacity, and RAM use are validated
before programming (PR 02 Day 05 gate).

**Consequences:** All H-series slot math is board-derived; simulator slot sizes
cannot be cited as physical evidence.

**Traceability:** Contract §02 (staging/readback digests per partition);
threat model §03 (option-byte record is part of the experiment baseline).

## ADR-003 — Update mode and swap strategy

**Status:** Proposed — decision point after PR 02 Day 05/06 feasibility

**Context:** Overwrite-only and swap (with scratch) modes have different
trade-offs: overwrite is simpler and gives natural downgrade refusal points;
swap enables trial/revert, which P03/P04-style cases physically require.

**Decision path:** Choose a supported *reversible* swap mode if the trailer and
scratch layout validate on the H755; keep overwrite-only as a separate profile.
Do not claim overwrite downgrade protection and trial/revert coexist by default.

**Open questions:** Scratch sector placement across banks; whether the H755
bank access rules affect swap performance enough to matter for campaigns.

**Traceability:** Threat model §02-B (trial/revert recovery); PR 04 gate
(transport is local demonstration, not OTA).

## ADR-004 — Rollback trust and security counter

**Status:** Proposed — decision point in PR 05

**Context:** Software-version downgrade checks are policy, not tamper
resistance. A monotonic security counter needs trustworthy storage; the H755's
native options (and an external secure element) must be assessed before any
counter claim.

**Decision path:** Software-version comparison is mandatory (H10/H11).
Trusted-counter cases (H12/H13) remain NOT_EXECUTED unless a trustworthy
backend is demonstrated; a flash-backed journal, if built, is labeled
experimental and can never yield a hardware-backed PASS.

**Traceability:** Contract §05 (counter semantics); threat model §03.

## ADR-005 — CM4 startup gating policy

**Status:** Decided (PR 01 Day 02, verified on board PR 06 Day 16)

**Context:** The H755 boots M7 first; CM4 must be held at reset and released
under M7 control. An independently starting M4 would invalidate
absence-of-execution claims for invalid-pair cases.

**Decision:** M4 never starts independently. Boot chain: MCUboot validates M7 →
M7 validates the M4 image through MCUboot multi-image dependency (PR 06) → M7
releases CM4 from reset only after validation. Until PR 06, a deliberately
non-executing M4 (held at reset) is the baseline, and the hold mechanism is
verified on the actual board before any dual-image work.

**Consequences:** H14–H17 pair cases depend on PR 06; PR 02–PR 05 run with M4
held. The mechanism is verified, not assumed — a board-specific startup quirk
blocks dual-core work until resolved.

**Traceability:** Threat model §02-C/D; PR 06 gate.

---

## Traceability summary

| Decision | Threat model | Contract section | Gate PR |
|---|---|---|---|
| ADR-001 Zephyr | §02-A | §02 | PR 02 |
| ADR-002 flash layout | §03 | §02 | PR 02 |
| ADR-003 update mode | §02-B | §04–§05 | PR 02/04 |
| ADR-004 rollback trust | §03 | §05 | PR 05 |
| ADR-005 CM4 gating | §02-C/D | §03, §05 | PR 06 |
