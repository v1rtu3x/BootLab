"""Independent assertions for the pre-provisioned CM7 baseline."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from bootlab.oracles import OracleResult

if TYPE_CHECKING:
    from bootlab.backends.stm32_hil import FirmwareBaseline, HilCapture


HIL_EXIT_CODES = {"PASS": 0, "FAIL": 1, "NOT_EXECUTED": 2, "NOT_REACHED": 3, "ERROR": 4}


def evaluate_hil(
    capture: HilCapture, expected_version: str, baseline: FirmwareBaseline | None
) -> OracleResult:
    obs = capture.observation
    details = {
        "session_id": capture.session_id,
        "board_alias": capture.board_alias,
        "reset_requested_at": capture.reset_requested_at,
        "observation": asdict(obs) if obs else None,
        "readback": capture.readback,
        "transport": capture.transport,
        "scope": "Pre-provisioned CM7 boot after reset; no update or power-cycle claim",
    }
    if capture.not_executed and not capture.reset_requested_at:
        return OracleResult(False, "NOT_EXECUTED", details | {"reason": capture.error})
    if (
        capture.error
        or baseline is None
        or not (
            obs
            and obs.session_id == capture.session_id
            and capture.board_alias
            and capture.reset_requested_at
            and capture.raw_uart
            and capture.transport
            and set(capture.readback) == set(baseline.images)
        )
    ):
        return OracleResult(
            False,
            "ERROR",
            details
            | {
                "reason": capture.error
                or "missing or inconsistent session, provenance, or readback"
            },
        )
    checks = {
        "firmware_name": obs.firmware_name == "bootlab-hil-m7",
        "firmware_version": obs.firmware_version == expected_version,
        "firmware_build": obs.firmware_build_id == baseline.build_id,
        "bootloader_version": obs.bootloader_version == baseline.bootloader_version,
        "self_test": obs.self_test == "pass",
        "readback_matches": capture.readback == baseline.image_hashes,
    }
    passed = all(checks.values())
    return OracleResult(
        passed,
        "PASS" if passed else "FAIL",
        details
        | {
            "checks": checks,
            "expected_version": expected_version,
            "expected_build_id": baseline.build_id,
            "expected_bootloader_version": baseline.bootloader_version,
            "reference_image_hashes": baseline.image_hashes,
            "firmware_pins": baseline.pins,
        },
    )
