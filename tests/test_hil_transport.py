from __future__ import annotations

import errno
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from bootlab.backends import hil_transport
from bootlab.backends.hil_config import HilBoardConfig, HilConfigError
from bootlab.backends.hil_transport import HilTransportError, board_lease

SERIAL = "0123456789ABCDEF01234567"
PORT = "/dev/ttyACM0"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(hil_transport, "_LOCK_DIR", tmp_path / "locks")
    return HilBoardConfig.model_validate(
        {"board_alias": "bench-1", "serial_ports": [PORT], "probe_allowlist": [SERIAL]}
    )


def _discover():
    return [{"serial": SERIAL, "tty": PORT, "authorized": "1"}]


def test_config_accepts_template_and_resolves_executable(tmp_path):
    template = (ROOT / "config/hil.board.yaml.example").read_text()
    local = tmp_path / "local.yaml"
    local.write_text(template.replace("REPLACE-WITH-STLINK-SERIAL", SERIAL.lower()))
    config = HilBoardConfig.from_file(local)
    assert config.probe_allowlist == (SERIAL,)
    assert config.partitions.slot0_image_limit == 131072
    assert config.timeouts.uart_boot_banner == 15

    local.write_text(local.read_text() + f"\ntools:\n  st_flash: '{sys.executable}'\n")
    assert HilBoardConfig.from_file(local).tools.resolve("st-flash") == str(
        Path(sys.executable).resolve()
    )
    local.write_text(local.read_text().replace(sys.executable, "/nonexistent/st-flash"))
    with pytest.raises(HilConfigError, match="unavailable"):
        HilBoardConfig.from_file(local).tools.resolve("st-flash")


@pytest.mark.parametrize(
    "override",
    [
        {"serial_ports": ["ttyACM0"]},
        {"serial_ports": ["/dev/../tmp/test"]},
        {"probe_allowlist": ["REPLACE-WITH-STLINK-SERIAL"]},
        {"probe_allowlist": [SERIAL, SERIAL.lower()]},
        {"timeouts": {"flash_write": float("inf")}},
        {"timeouts": {"flash_erase": 0}},
        {"timeouts": {"probe_connect": True}},
        {"tools": {"st_flash": "tools/st-flash"}},
        {"partitions": {"boot": [0x08040000, 0x40000]}},
    ],
)
def test_config_rejects_invalid_bench_values(config, override):
    with pytest.raises(ValidationError):
        HilBoardConfig.model_validate(config.model_dump() | override)


def test_opt_in_is_required_before_discovery_or_locking(config):
    discover = MagicMock()
    with pytest.raises(HilTransportError, match="--enable-hil"):
        with board_lease(config, discover):
            pytest.fail("unexpected lease")
    discover.assert_not_called()
    assert not hil_transport._LOCK_DIR.exists()


@pytest.mark.parametrize(
    "probes,match",
    [
        ([], "exactly one"),
        (_discover() * 2, "exactly one"),
        ([{"serial": "FEDCBA9876543210FEDCBA98", "tty": PORT}], "not authorized"),
        ([{"serial": SERIAL, "tty": PORT, "authorized": "0"}], "not authorized"),
        ([{"serial": SERIAL, "tty": "/dev/ttyACM1"}], "does not match"),
        ([{"serial": SERIAL}], "no discovered UART"),
    ],
)
def test_mismatched_or_missing_board_fails_before_locking(config, probes, match):
    with pytest.raises(HilTransportError, match=match):
        with board_lease(config, lambda: probes, enabled=True):
            pytest.fail("unexpected lease")
    assert not hil_transport._LOCK_DIR.exists()


def test_busy_lease_releases_on_error_and_accepts_stale_file(config):
    with pytest.raises(RuntimeError, match="simulated failure"):
        with board_lease(config, _discover, enabled=True) as transport:
            with pytest.raises(HilTransportError, match="lease is busy"):
                with board_lease(config, _discover, enabled=True):
                    pytest.fail("unexpected concurrent lease")
            raise RuntimeError("simulated failure")
    assert list(hil_transport._LOCK_DIR.glob("*.lock"))
    with pytest.raises(HilTransportError, match="no longer active"):
        transport.st_flash("reset", timeout=1)
    with board_lease(config, _discover, enabled=True):
        pass


def test_busy_uart_releases_lease(config, monkeypatch):
    with board_lease(config, _discover, enabled=True) as transport:
        with monkeypatch.context() as patch:
            patch.setattr(
                hil_transport.os,
                "open",
                MagicMock(side_effect=OSError(errno.EBUSY, "busy")),
            )
            with pytest.raises(HilTransportError, match="opened exclusively"):
                with transport.open_uart():
                    pytest.fail("unexpected UART")
    with board_lease(config, _discover, enabled=True):
        pass


def test_hot_unplug_refuses_to_start_tool(config, monkeypatch):
    start = MagicMock()
    monkeypatch.setattr(hil_transport.subprocess, "Popen", start)
    discover = MagicMock(side_effect=[_discover(), _discover(), []])
    with board_lease(config, discover, enabled=True) as transport:
        with pytest.raises(HilTransportError, match="exactly one"):
            transport.st_flash("reset", timeout=1)
    start.assert_not_called()


@pytest.mark.parametrize("timeout", [False, True])
def test_flash_process_failure_is_bounded_and_releases_lease(
    config, monkeypatch, timeout
):
    monkeypatch.setattr(shutil, "which", lambda _: "/tools/st-flash")
    proc = MagicMock(pid=12345, returncode=1)
    if timeout:
        proc.communicate.side_effect = subprocess.TimeoutExpired("st-flash", 1)
    else:
        proc.communicate.return_value = ("", "write failed")
    start = MagicMock(return_value=proc)
    kill = MagicMock()
    monkeypatch.setattr(hil_transport.subprocess, "Popen", start)
    monkeypatch.setattr(hil_transport.os, "killpg", kill)
    with pytest.raises(
        HilTransportError, match="timed out" if timeout else "write failed"
    ):
        with board_lease(config, _discover, enabled=True) as transport:
            transport.st_flash("write", "/mock/image.bin", "0x08000000", timeout=1)
    assert start.call_args.args[0][:4] == [
        "/tools/st-flash",
        "--serial",
        SERIAL,
        "--connect-under-reset",
    ]
    assert start.call_args.kwargs["start_new_session"] is True
    if timeout:
        kill.assert_called_once_with(proc.pid, hil_transport.signal.SIGKILL)
        proc.wait.assert_called_once()
    else:
        kill.assert_not_called()
    with board_lease(config, _discover, enabled=True):
        pass


@pytest.mark.parametrize(
    "script,args,match",
    [
        ("flash_guarded.py", ["--dry-run"], "requires --enable-hil"),
        ("capture_boot.py", [], "requires --enable-hil"),
        ("capture_boot.py", ["--enable-hil", "--cycles", "0"], "must be positive"),
    ],
)
def test_standalone_tools_reject_unsafe_arguments_before_access(
    tmp_path, script, args, match
):
    out = tmp_path / "report.json"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/hil" / script), "--out", str(out), *args],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 2
    assert match in result.stderr
    assert not out.exists()
