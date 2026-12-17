"""Linux board ownership and bounded subprocess transport for the HIL bench."""

from __future__ import annotations

import fcntl
import hashlib
import os
import signal
import stat
import subprocess
import tempfile
import termios
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from bootlab.backends.hil_config import HilBoardConfig

ProbeDiscovery = Callable[[], list[dict[str, str | None]]]
_LOCK_DIR = Path(f"/tmp/bootlab-hil-{os.getuid()}")


class HilTransportError(RuntimeError):
    """A bench ownership or transport failure, never a device verdict."""


class HilBoardUnavailable(HilTransportError):
    """No connected probe was discovered."""


@dataclass(frozen=True)
class BoardIdentity:
    serial: str
    uart: Path


def _select_board(
    config: HilBoardConfig, discover: ProbeDiscovery, port: Path | None
) -> BoardIdentity:
    try:
        probes = discover()
    except OSError as exc:
        raise HilTransportError("ST-LINK discovery failed") from exc
    if not probes:
        raise HilBoardUnavailable(
            "expected exactly one connected ST-LINK probe; none found"
        )
    if len(probes) != 1:
        raise HilTransportError("expected exactly one connected ST-LINK probe")
    probe = probes[0]
    serial = (probe.get("serial") or "").upper()
    tty = probe.get("tty")
    if serial not in config.probe_allowlist or probe.get("authorized") == "0":
        raise HilTransportError(
            "ST-LINK probe is not authorized by local configuration"
        )
    if not tty:
        raise HilTransportError("the selected ST-LINK has no discovered UART")
    uart = Path(tty).resolve()
    allowed = {path.resolve() for path in config.serial_ports}
    if uart not in allowed or (port is not None and port.resolve() != uart):
        raise HilTransportError(
            "the selected UART does not match the ST-LINK configuration"
        )
    return BoardIdentity(serial, uart)


@contextmanager
def board_lease(
    config: HilBoardConfig,
    discover: ProbeDiscovery,
    *,
    enabled: bool = False,
    port: Path | None = None,
) -> Iterator[HilTransport]:
    """Own the configured bench through cleanup; lock files are never unlinked."""
    if enabled is not True:
        raise HilTransportError("hardware access requires explicit --enable-hil opt-in")
    identity = _select_board(config, discover, port)
    lock_dir = _LOCK_DIR
    try:
        lock_dir.mkdir(mode=0o700, exist_ok=True)
        attrs = lock_dir.lstat()
        if (
            not stat.S_ISDIR(attrs.st_mode)
            or attrs.st_uid != os.getuid()
            or attrs.st_mode & 0o077
        ):
            raise HilTransportError("unsafe HIL lock directory")
        fd = os.open(
            lock_dir / f"{identity.serial}.lock",
            os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
        )
    except OSError as exc:
        raise HilTransportError("could not open HIL lease lock") from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise HilTransportError("HIL lease lock is not a regular file")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HilTransportError("board lease is busy") from None
        transport = HilTransport(config, identity, discover)
        transport._active = True
        try:
            transport._check_board()
            yield transport
        finally:
            transport._active = False
    finally:
        os.close(fd)


class HilTransport:
    """Operations against one board, valid only inside its lease."""

    def __init__(
        self, config: HilBoardConfig, identity: BoardIdentity, discover: ProbeDiscovery
    ) -> None:
        self.config = config
        self.identity = identity
        self._discover = discover
        self._active = False

    def _check_board(self) -> None:
        if not self._active:
            raise HilTransportError("board lease is no longer active")
        if (
            _select_board(self.config, self._discover, self.identity.uart)
            != self.identity
        ):
            raise HilTransportError("board identity changed during the lease")

    def st_flash(self, *args: str, timeout: float) -> str:
        self._check_board()
        return self._run(
            "st-flash",
            "--serial",
            self.identity.serial,
            "--connect-under-reset",
            *args,
            timeout=timeout,
        )

    def imgtool(self, *args: str) -> str:
        if not self._active:
            raise HilTransportError("board lease is no longer active")
        return self._run("imgtool", *args, timeout=self.config.timeouts.probe_connect)

    def provenance(self) -> dict:
        self._check_board()
        return {
            "st_flash_version": self._run(
                "st-flash", "--version", timeout=self.config.timeouts.probe_connect
            ).strip(),
            "timeouts": self.config.timeouts.model_dump(),
        }

    def readback_digest(
        self, address: int, size: int, *, secondary: bool = False
    ) -> str:
        regions = (
            (self.config.partitions.slot1,)
            if secondary
            else (self.config.partitions.boot, self.config.partitions.slot0)
        )
        if not any(
            address == base and 0 < size <= capacity for base, capacity in regions
        ):
            raise HilTransportError("readback is outside the HIL baseline regions")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "readback.bin"
            self.st_flash(
                "read",
                str(path),
                hex(address),
                hex(size),
                timeout=self.config.timeouts.probe_connect,
            )
            data = path.read_bytes()
        if len(data) < size:
            raise HilTransportError("short firmware readback")
        return hashlib.sha256(data[:size]).hexdigest()

    def _run(self, tool: str, *args: str, timeout: float) -> str:
        try:
            proc = subprocess.Popen(
                [self.config.tools.resolve(tool), *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                start_new_session=True,
            )
        except OSError as exc:
            raise HilTransportError(f"could not start {tool}") from exc
        with proc:
            try:
                stdout, stderr = proc.communicate(timeout=timeout)
            except BaseException as exc:
                # Kill the full tool process group before releasing the lease.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                if isinstance(exc, subprocess.TimeoutExpired):
                    raise HilTransportError(
                        f"{tool} timed out after {timeout}s"
                    ) from None
                raise
        if proc.returncode != 0:
            diagnostic = stderr.strip() or stdout.strip()
            diagnostic = diagnostic.replace(self.identity.serial, "<probe>")
            raise HilTransportError(
                f"{tool} failed (exit {proc.returncode}): {diagnostic}"
            )
        return stdout + stderr

    @contextmanager
    def open_uart(self) -> Iterator[int]:
        self._check_board()
        fd = None
        try:
            fd = os.open(
                self.identity.uart,
                os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_NOFOLLOW,
            )
            fcntl.ioctl(fd, termios.TIOCEXCL)
            attrs = termios.tcgetattr(fd)
            attrs[:6] = [
                0,
                0,
                termios.CS8 | termios.CREAD | termios.CLOCAL,
                0,
                termios.B115200,
                termios.B115200,
            ]
            attrs[6][termios.VMIN] = 0
            attrs[6][termios.VTIME] = 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            termios.tcflush(fd, termios.TCIOFLUSH)
        except (OSError, termios.error) as exc:
            if fd is not None:
                os.close(fd)
            raise HilTransportError(
                "configured UART could not be opened exclusively"
            ) from exc
        try:
            yield fd
        finally:
            os.close(fd)
