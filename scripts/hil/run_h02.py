#!/usr/bin/env python3
"""Execute the trusted trial upgrade on an already provisioned v1 CM7 bench."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import select
import tempfile
import termios
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from flash_guarded import check_rdp
from validate_update_image import inspect_image

from bootlab.backends.hil_config import HilBoardConfig, HilConfigError
from bootlab.backends.hil_discovery import discover_probes
from bootlab.backends.hil_transport import HilTransport, HilTransportError, board_lease
from bootlab.backends.stm32_hil import FirmwareBaseline, _exchange, parse_observation
from bootlab.evidence import begin_run, gather_provenance

ROOT = Path(__file__).resolve().parents[2]
APP = "app_m7-zephyr.signed.bin"
BOOT = "mcuboot-zephyr.bin"


def observe(
    transport: HilTransport, fd: int, folder: Path, label: str, *, reset: bool = True
):
    session = uuid4().hex
    raw = bytearray()
    try:
        termios.tcflush(fd, termios.TCIOFLUSH)
        if reset:
            transport.st_flash("reset", timeout=transport.config.timeouts.probe_connect)
        _exchange(fd, session, transport.config.timeouts.uart_boot_banner, raw)
        return parse_reset_capture(bytes(raw), session)
    finally:
        (folder / f"{label}.uart.log").write_bytes(raw)


def parse_reset_capture(raw: bytes, session: str):
    # ST-LINK can produce a partial bootloader preamble before the explicit
    # reset. Accept only the last preamble if no prior application emitted an event.
    lines = raw.splitlines(keepends=True)
    boot = [
        i for i, line in enumerate(lines) if line.startswith(b"*** Booting MCUboot ")
    ]
    if len(boot) > 1 and not any(
        line.startswith(b"HIL_") for line in lines[: boot[-1]]
    ):
        raw = b"".join(lines[boot[-1] :])
    return parse_observation(raw, session)


def request_trial(fd: int, session: str, timeout: float, log: Path) -> None:
    deadline = time.monotonic() + timeout
    pending = memoryview(f"HIL_TRIAL {session}\n".encode())
    raw = bytearray()
    expected = f"HIL_TRIAL_ACK session={session} status=0 swap=2".encode()
    try:
        while (remaining := deadline - time.monotonic()) > 0:
            readers, writers, _ = select.select(
                [fd], [fd] if pending else [], [], remaining
            )
            if readers:
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    chunk = None
                if chunk == b"":
                    raise HilTransportError("UART disconnected during trial request")
                if chunk:
                    raw.extend(chunk)
                if len(raw) > 8192:
                    raise HilTransportError(
                        "trial acknowledgement exceeded the capture limit"
                    )
                lines = [line.rstrip(b"\r") for line in raw.split(b"\n")[:-1]]
                acks = [line for line in lines if line.startswith(b"HIL_TRIAL_ACK")]
                if acks:
                    if pending or acks != [expected]:
                        raise HilTransportError(
                            "firmware did not acknowledge this session's test swap"
                        )
                    return
            if writers:
                try:
                    pending = pending[os.write(fd, pending) :]
                except BlockingIOError:
                    continue
        raise HilTransportError("no trial acknowledgement before timeout")
    finally:
        log.write_bytes(raw)


def require_boot(observation, version: str, firmware: FirmwareBaseline) -> None:
    if (
        observation.firmware_name != "bootlab-hil-m7"
        or observation.firmware_version != version
        or observation.firmware_build_id != firmware.build_id
        or observation.bootloader_version != firmware.bootloader_version
        or observation.self_test != "pass"
    ):
        raise HilTransportError(
            f"runtime observation did not match expected {version} firmware"
        )


def run_case(
    transport: HilTransport,
    v1: FirmwareBaseline,
    v2: FirmwareBaseline,
    folder: Path,
    details: dict,
    *,
    stage: bool = True,
) -> None:
    cfg = transport.config
    primary, _ = cfg.partitions.slot0
    secondary, capacity = cfg.partitions.slot1
    boot, _ = cfg.partitions.boot
    timeouts = cfg.timeouts
    candidate = v2.images[APP]
    details["rdp"] = check_rdp(transport)
    details["transport"] = transport.provenance()
    if transport.readback_digest(boot, len(v1.images[BOOT])) != v1.image_hashes[BOOT]:
        raise HilTransportError("board bootloader does not match the v1 corpus")
    if transport.readback_digest(primary, len(v1.images[APP])) != v1.image_hashes[APP]:
        raise HilTransportError(
            "board primary does not match the pre-provisioned v1 corpus"
        )
    with tempfile.TemporaryDirectory() as work:
        image = Path(work) / APP
        image.write_bytes(candidate)
        transport.imgtool(
            "verify",
            "-k",
            str(ROOT / "firmware/hil/keys/ecdsa-p256-dev-public.pem"),
            str(image),
        )
        with transport.open_uart() as fd:
            observation = observe(transport, fd, folder, "baseline")
            details["baseline"] = asdict(observation)
            require_boot(observation, "1.0.0", v1)
            if stage:
                details["secondary_write_started"] = True
                transport.st_flash(
                    "erase", hex(secondary), hex(capacity), timeout=timeouts.flash_erase
                )
                transport.st_flash(
                    "write", str(image), hex(secondary), timeout=timeouts.flash_write
                )
            details["staged_sha256"] = transport.readback_digest(
                secondary, len(candidate), secondary=True
            )
            if details["staged_sha256"] != v2.image_hashes[APP]:
                raise HilTransportError("staged v2 digest mismatch")
            # Debug reads may reset the CPU; obtain a fresh session after staging.
            observation = observe(transport, fd, folder, "staged")
            details["staged_boot"] = asdict(observation)
            require_boot(observation, "1.0.0", v1)
            details["trial_requested"] = True
            request_trial(
                fd,
                observation.session_id,
                timeouts.probe_connect,
                folder / "trial-ack.uart.log",
            )
            trial = observe(transport, fd, folder, "trial")
            details["trial"] = asdict(trial)
            require_boot(trial, "2.0.0", v2)
            details["trial_primary_sha256"] = transport.readback_digest(
                primary, len(candidate)
            )
            if details["trial_primary_sha256"] != v2.image_hashes[APP]:
                raise HilTransportError("trial primary digest does not match staged v2")
            restored = observe(transport, fd, folder, "restored")
            details["restored"] = asdict(restored)
            require_boot(restored, "1.0.0", v1)
            details["restored_primary_sha256"] = transport.readback_digest(
                primary, len(v1.images[APP])
            )
            if details["restored_primary_sha256"] != v1.image_hashes[APP]:
                raise HilTransportError(
                    "restored primary digest does not match baseline v1"
                )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-hil", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--approve-secondary-write", action="store_true")
    mode.add_argument(
        "--approve-staged-trial",
        action="store_true",
        help="verify an already staged image, then request trial without restaging",
    )
    parser.add_argument("--config", type=Path, default=ROOT / "config/hil.local.yaml")
    args = parser.parse_args()
    if not args.enable_hil:
        parser.error("requires --enable-hil")
    try:
        cfg = HilBoardConfig.from_file(args.config)
        v1, v2 = [
            FirmwareBaseline.load(ROOT, version, output=ROOT / "out/hil-update" / name)
            for name, version in (("v1", "1.0.0"), ("v2", "2.0.0"))
        ]
        for firmware, version in ((v1, "1.0.0"), (v2, "2.0.0")):
            inspect_image(firmware.images[APP], version, firmware.build_id)
        if v1.images[BOOT] != v2.images[BOOT]:
            raise ValueError("v1 and v2 were not built with identical bootloaders")
    except (OSError, ValueError, KeyError, TypeError, HilConfigError) as exc:
        parser.exit(1, f"H02 preflight failed: {exc}\n")

    run_id = begin_run(
        ROOT, "hil-update", gather_provenance(ROOT), {"scenario_id": "H02"}
    )
    folder = ROOT / "evidence/runs" / run_id / "H02"
    folder.mkdir()
    for label, firmware in (("v1", v1), ("v2", v2)):
        for name, data in (
            firmware.images
            | {
                "smoke-report.json": firmware.build_report,
                "manifest.lock.yaml": firmware.manifest,
            }
        ).items():
            (folder / f"{label}-{name}").write_bytes(data)
    details = {
        "case_id": "H02",
        "board_alias": cfg.board_alias,
        "run_id": run_id,
        "reference_hashes": {"v1": v1.image_hashes, "v2": v2.image_hashes},
        "firmware_pins": {"v1": v1.pins, "v2": v2.pins},
        "verdict": "ERROR",
    }
    try:
        with board_lease(cfg, discover_probes, enabled=True) as transport:
            run_case(
                transport, v1, v2, folder, details, stage=args.approve_secondary_write
            )
        details["verdict"] = "PASS"
    except (HilConfigError, HilTransportError, OSError, termios.error) as exc:
        details["error"] = str(exc)
        if details.get("secondary_write_started") or details.get("trial_requested"):
            details["recovery_required"] = (
                "Verify v1 runtime and readback before reusing the board. Do not retry writes blindly."
            )
    finally:
        details["artifacts"] = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.iterdir())
            if p.is_file()
        }
        (folder / "h02.json").write_text(json.dumps(details, indent=2) + "\n")
    print(f"H02 verdict: {details['verdict']}\nEvidence: {folder}")
    if "error" in details:
        print(details["error"])
    return 0 if details["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
