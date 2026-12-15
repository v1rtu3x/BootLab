"""Reset and observe a pre-provisioned CM7 board; do not evaluate a verdict."""

from __future__ import annotations

import os
import re
import select
import termios
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from bootlab.backends.hil_config import HilBoardConfig, HilConfigError
from bootlab.backends.hil_discovery import discover_probes
from bootlab.backends.hil_transport import HilTransportError, board_lease

_BOOT = re.compile(rb"\*\*\* Booting MCUboot (\S+) \*\*\*")
_BANNER = re.compile(rb"HIL_BANNER name=([\w.-]+) version=([\w.+-]+) build=([\w.-]+)")
_SELF_TEST = re.compile(rb"HIL_SELF_TEST status=(pass|fail)")
_OBSERVATION = re.compile(
    rb"HIL_OBSERVATION session=([0-9a-f]{32}) name=([\w.-]+) "
    rb"version=([\w.+-]+) build=([\w.-]+) self_test=(pass|fail) "
    rb"reset_status=(-?\d{1,10}) reset_flags=(0x[0-9a-fA-F]{8})"
)
_UART_LIMIT = 64 * 1024


@dataclass(frozen=True)
class BootObservation:
    session_id: str
    observed_at: str
    bootloader_version: str
    firmware_name: str
    firmware_version: str
    firmware_build_id: str
    self_test: str
    reset_flags: int


@dataclass(frozen=True)
class HilCapture:
    session_id: str
    board_alias: str | None
    reset_requested_at: str | None
    raw_uart: bytes
    observation: BootObservation | None = None
    error: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _lines(raw: bytes) -> list[bytes]:
    # Ignore an incomplete tail, never treat a partial frame as an event.
    return [line.removesuffix(b"\r") for line in raw.split(b"\n")[:-1]]


def parse_observation(raw: bytes, session_id: str) -> BootObservation:
    """Validate framing and session, not the expected firmware or self-test result."""
    lines = _lines(raw)

    def event(
        prefix: bytes, pattern: re.Pattern[bytes]
    ) -> tuple[int, tuple[bytes, ...]]:
        candidates = [
            (i, line) for i, line in enumerate(lines) if line.startswith(prefix)
        ]
        if len(candidates) != 1:
            raise HilTransportError(
                f"missing or duplicate UART event: {prefix.decode()}"
            )
        index, line = candidates[0]
        match = pattern.fullmatch(line)
        if match is None:
            raise HilTransportError(f"malformed UART event: {prefix.decode()}")
        return index, match.groups()

    boot_idx, (bootloader,) = event(b"*** Booting MCUboot", _BOOT)
    banner_idx, identity = event(b"HIL_BANNER", _BANNER)
    self_idx, (startup_test,) = event(b"HIL_SELF_TEST", _SELF_TEST)
    obs_idx, (session, name, version, build, test, reset_status, flags) = event(
        b"HIL_OBSERVATION", _OBSERVATION
    )
    if not boot_idx < banner_idx < self_idx < obs_idx:
        raise HilTransportError("UART events arrived out of order")
    if session.decode() != session_id:
        raise HilTransportError("UART observation belongs to a different session")
    if identity != (name, version, build) or startup_test != test:
        raise HilTransportError("startup and session observations disagree")
    if int(reset_status) != 0:
        raise HilTransportError("firmware could not read or clear reset flags")
    return BootObservation(
        session_id,
        _now(),
        bootloader.decode("ascii", errors="replace"),
        name.decode(),
        version.decode(),
        build.decode(),
        test.decode(),
        int(flags, 16),
    )


def _exchange(fd: int, session_id: str, timeout: float, raw: bytearray) -> None:
    request = memoryview(f"HIL_SESSION {session_id}\n".encode())
    deadline = time.monotonic() + timeout
    ready_for_request = False
    while (remaining := deadline - time.monotonic()) > 0:
        reading, writing, _ = select.select(
            [fd], [fd] if ready_for_request and request else [], [], remaining
        )
        if reading:
            try:
                chunk = os.read(fd, 4096)
            except BlockingIOError:
                continue
            if not chunk:
                raise HilTransportError("UART disconnected during observation")
            raw.extend(chunk)
            if len(raw) > _UART_LIMIT:
                raise HilTransportError("UART capture exceeded its byte limit")
            lines = _lines(raw)
            if any(line.startswith(b"HIL_OBSERVATION") for line in lines):
                if request:
                    raise HilTransportError(
                        "UART observation preceded the session request"
                    )
                return
            ready_for_request = any(_SELF_TEST.fullmatch(line) for line in lines)
        if writing:
            try:
                request = request[os.write(fd, request) :]
            except BlockingIOError:
                continue
    raise HilTransportError("timed out waiting for a complete UART observation")


class Stm32HilAdapter:
    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path

    def observe_boot(self, *, enabled: bool = False) -> HilCapture:
        session_id = uuid4().hex
        raw = bytearray()
        alias = None
        reset_at = None
        if not enabled:
            return HilCapture(session_id, None, None, b"", error="HIL opt-in required")
        try:
            cfg = HilBoardConfig.from_file(self.config_path)
            alias = cfg.board_alias
            with board_lease(cfg, discover_probes, enabled=enabled) as transport:
                with transport.open_uart() as fd:
                    termios.tcflush(fd, termios.TCIOFLUSH)
                    reset_at = _now()
                    transport.st_flash("reset", timeout=cfg.timeouts.probe_connect)
                    _exchange(fd, session_id, cfg.timeouts.uart_boot_banner, raw)
                    observation = parse_observation(bytes(raw), session_id)
        except (HilConfigError, HilTransportError, OSError, termios.error) as exc:
            return HilCapture(session_id, alias, reset_at, bytes(raw), error=str(exc))
        return HilCapture(
            session_id, alias, reset_at, bytes(raw), observation=observation
        )
