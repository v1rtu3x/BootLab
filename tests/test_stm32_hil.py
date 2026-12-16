from __future__ import annotations

import json
import socket
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import MagicMock

import pytest
import yaml
from click.testing import CliRunner
from pydantic import ValidationError

from bootlab.backends import hil_discovery, stm32_hil
from bootlab.backends.hil_transport import HilTransportError
from bootlab.cli import main
from bootlab.hil_oracle import evaluate_hil
from bootlab.scenario import STM32_HIL_PROFILE, Scenario

SESSION = "1234567890abcdef" * 2
BOOT = (
    b"*** Booting MCUboot v2.5.0 ***\r\n"
    b"HIL_BANNER name=bootlab-hil-m7 version=0.2.0-dev build=abcdef123456\r\n"
    b"HIL_SELF_TEST status=fail\r\n"
)
RESPONSE = (
    f"HIL_OBSERVATION session={SESSION} name=bootlab-hil-m7 "
    "version=0.2.0-dev build=abcdef123456 self_test=fail reset_status=0 "
    "reset_flags=0x00000001\r\n"
).encode()


def _scenario():
    return {
        "id": "H01",
        "name": "Test observation",
        "category": "baseline",
        "profile": STM32_HIL_PROFILE,
        "backend": "stm32_hil",
        "operation": "boot",
        "expect": {"booted_version": "1.0.0"},
    }


def test_observation_preserves_a_device_reported_failure_without_evaluating_it():
    result = stm32_hil.parse_observation(BOOT + RESPONSE, SESSION)
    assert result.self_test == "fail"
    assert result.firmware_build_id == "abcdef123456"
    assert result.firmware_version == "0.2.0-dev"
    assert result.reset_flags == 1
    assert result.observed_at.endswith("+00:00")


@pytest.mark.parametrize(
    "data, error",
    [
        (BOOT, "missing"),
        (BOOT + RESPONSE[:-1], "missing"),
        (BOOT.split(b"\r\n", 1)[1] + RESPONSE, "missing"),
        (BOOT + RESPONSE * 2, "duplicate"),
        (BOOT + RESPONSE.replace(SESSION.encode(), b"f" * 32), "different session"),
        (BOOT + RESPONSE.replace(b"0x00000001", b"bad"), "malformed"),
        (BOOT + RESPONSE.replace(b"reset_status=0", b"reset_status=-1"), "reset flags"),
        (BOOT + RESPONSE.replace(b"build=abcdef123456", b"build=other"), "disagree"),
        (RESPONSE + BOOT, "out of order"),
    ],
)
def test_invalid_uart_observation_is_rejected(data, error):
    with pytest.raises(HilTransportError, match=error):
        stm32_hil.parse_observation(data, SESSION)


def test_early_replayed_observation_is_rejected_before_request():
    host, board = socket.socketpair()
    with host, board:
        board.sendall(BOOT + RESPONSE)
        raw = bytearray()
        with pytest.raises(HilTransportError, match="preceded the session request"):
            stm32_hil._exchange(host.fileno(), SESSION, 1, raw)
        assert raw == BOOT + RESPONSE


def test_exchange_handles_fragmented_reads_and_partial_write(monkeypatch):
    chunks = iter([BOOT[:35], BOOT[35:], RESPONSE[:20], RESPONSE[20:]])
    ready = iter(
        [
            ([1], [], []),
            ([1], [], []),
            ([], [1], []),
            ([], [1], []),
            ([1], [], []),
            ([1], [], []),
        ]
    )
    monkeypatch.setattr(stm32_hil.select, "select", lambda *_: next(ready))
    monkeypatch.setattr(stm32_hil.os, "read", lambda *_: next(chunks))
    write = MagicMock(side_effect=[3, len(f"HIL_SESSION {SESSION}\n") - 3])
    monkeypatch.setattr(stm32_hil.os, "write", write)
    raw = bytearray()
    stm32_hil._exchange(1, SESSION, 1, raw)
    assert bytes(write.call_args_list[0].args[1]) == f"HIL_SESSION {SESSION}\n".encode()
    assert bytes(write.call_args_list[1].args[1]).startswith(b"_SESSION ")
    assert raw == BOOT + RESPONSE


@pytest.mark.parametrize(
    "override",
    [
        {"operation": "upgrade"},
        {"profile": "mcuboot_swap_reference"},
        {"backend_args": {"image": "other.bin"}},
        {"fault": {"type": "reset"}},
        {"expect": {"verify_rejected": True}},
    ],
)
def test_schema_refuses_unsupported_hil_operations(override):
    with pytest.raises(ValidationError, match="stm32_hil"):
        Scenario.model_validate(_scenario() | override)


def test_adapter_failure_preserves_raw_capture(tmp_path, monkeypatch):
    config = tmp_path / "board.yaml"
    config.write_text(
        "board_alias: fake\nserial_ports: [/dev/ttyACM0]\n"
        "probe_allowlist: ['1234567890abcdef12345678']\n"
    )
    transport = MagicMock()
    transport.open_uart.return_value.__enter__.return_value = 987

    @contextmanager
    def lease(*_args, **_kwargs):
        yield transport

    def incomplete(_fd, _session, _timeout, raw):
        raw.extend(BOOT)
        raise HilTransportError("incomplete UART observation")

    monkeypatch.setattr(stm32_hil, "board_lease", lease)
    monkeypatch.setattr(stm32_hil.termios, "tcflush", MagicMock())
    monkeypatch.setattr(stm32_hil, "_exchange", incomplete)
    capture = stm32_hil.Stm32HilAdapter(config).observe_boot(enabled=True)
    transport.st_flash.assert_called_once_with("reset", timeout=10)
    transport.open_uart.return_value.__exit__.assert_called_once()
    assert capture.observation is None
    assert capture.error == "incomplete UART observation"
    assert capture.raw_uart == BOOT


def test_failed_reset_does_not_consume_uart(tmp_path, monkeypatch):
    config = tmp_path / "board.yaml"
    config.write_text(
        "board_alias: fake\nserial_ports: [/dev/ttyACM0]\n"
        "probe_allowlist: ['1234567890abcdef12345678']\n"
    )
    transport = MagicMock()
    transport.st_flash.side_effect = HilTransportError("reset exited with error")

    @contextmanager
    def lease(*_args, **_kwargs):
        yield transport

    monkeypatch.setattr(stm32_hil, "board_lease", lease)
    monkeypatch.setattr(stm32_hil.termios, "tcflush", MagicMock())
    exchange = MagicMock()
    monkeypatch.setattr(stm32_hil, "_exchange", exchange)
    capture = stm32_hil.Stm32HilAdapter(config).observe_boot(enabled=True)
    assert capture.error == "reset exited with error"
    exchange.assert_not_called()


@pytest.mark.parametrize(
    "verdict,exit_code", [("PASS", 0), ("FAIL", 1), ("ERROR", 4), ("NOT_EXECUTED", 2)]
)
def test_cli_dispatch_archives_hil_verdict(tmp_path, monkeypatch, verdict, exit_code):
    scenario = tmp_path / "scenario.yaml"
    scenario.write_text(yaml.safe_dump(_scenario()))
    baseline = stm32_hil.FirmwareBaseline(
        "abcdef123456",
        "v2.5.0",
        {"app.bin": b"reference"},
        {"mcuboot": "physical-pin"},
        b"build report",
        b"firmware manifest",
    )
    monkeypatch.setattr(stm32_hil.FirmwareBaseline, "load", lambda *_: baseline)
    monkeypatch.setattr(
        "bootlab.cli.gather_provenance", lambda _: {"mcuboot_commit": "sim-pin"}
    )
    raw = BOOT + RESPONSE
    if verdict == "PASS":
        raw = raw.replace(b"0.2.0-dev", b"1.0.0").replace(b"=fail", b"=pass")
    capture = stm32_hil.HilCapture(
        SESSION,
        "bench",
        "2026-12-16T00:00:00+00:00",
        raw,
        observation=stm32_hil.parse_observation(raw, SESSION),
        readback=baseline.image_hashes,
        transport={"st_flash_version": "mock"},
    )
    if verdict == "ERROR":
        capture = replace(capture, observation=None, error="UART failed")
    elif verdict == "NOT_EXECUTED":
        capture = replace(
            capture,
            observation=None,
            reset_requested_at=None,
            error="no probe",
            not_executed=True,
            readback={},
        )
    observe = MagicMock(return_value=capture)
    monkeypatch.setattr(stm32_hil.Stm32HilAdapter, "observe_boot", observe)
    args = ["--workspace", str(tmp_path), "run-scenario", str(scenario)]
    runner = CliRunner()
    result = runner.invoke(main, args)
    assert result.exit_code == 1 and "--enable-hil" in result.output
    observe.assert_not_called()
    result = runner.invoke(main, [*args, "--enable-hil"])
    assert result.exit_code == exit_code, result.output
    observe.assert_called_once_with(enabled=True, baseline=baseline)
    (record,) = (tmp_path / "evidence" / "runs").glob("*/H01/record.json")
    report = json.loads(record.read_text())
    assert report["verdict"] == verdict
    assert report["passed"] is (verdict == "PASS")
    assert report["exit_status"] == exit_code
    assert report["mcuboot_commit"] == "physical-pin"
    assert (tmp_path / report["stdout_path"]).read_bytes() == raw
    assert (
        tmp_path / report["input_sha256"]["app.bin"]["path"]
    ).read_bytes() == b"reference"


def test_matrix_refuses_hardware_scenario(tmp_path):
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    (scenarios / "scenario.yaml").write_text(yaml.safe_dump(_scenario()))
    result = CliRunner().invoke(main, ["--workspace", str(tmp_path), "run-matrix"])
    assert result.exit_code == 1 and "only by explicit run-scenario" in result.output
    assert not (tmp_path / "evidence").exists()


def test_discovery_refuses_ambiguous_uart(tmp_path, monkeypatch):
    monkeypatch.setattr(hil_discovery, "SYSFS_USB", tmp_path)
    monkeypatch.setattr(hil_discovery, "_udevadm_properties", lambda _: {})
    device = tmp_path / "1-2"
    tty_dir = device / "1-2:1.0" / "tty"
    tty_dir.mkdir(parents=True)
    (device / "uevent").write_text("PRODUCT=483/374e/100\nSERIAL=fake\n")
    (tty_dir / "ttyACM0").mkdir()
    assert hil_discovery.discover_probes()[0]["tty"] == "/dev/ttyACM0"
    (tty_dir / "ttyACM1").mkdir()
    assert hil_discovery.discover_probes()[0]["tty"] is None


@pytest.mark.parametrize(
    "field,value,verdict",
    [
        ("firmware_version", "wrong-version", "FAIL"),
        ("firmware_build_id", "wrong-build", "FAIL"),
        ("self_test", "fail", "FAIL"),
        ("session_id", "stale-session", "ERROR"),
    ],
)
def test_oracle_rejects_individual_observation_mismatches(field, value, verdict):
    baseline = stm32_hil.FirmwareBaseline(
        "abcdef123456", "v2.5.0", {"app.bin": b"reference"}, {}, b"", b""
    )
    raw = (BOOT + RESPONSE).replace(b"=fail", b"=pass")
    observation = stm32_hil.parse_observation(raw, SESSION)
    capture = stm32_hil.HilCapture(
        SESSION,
        "bench",
        "reset-at",
        raw,
        observation=observation,
        readback=baseline.image_hashes,
        transport={"st_flash_version": "mock"},
    )
    assert evaluate_hil(capture, "0.2.0-dev", baseline).passed
    invalid = replace(capture, observation=replace(observation, **{field: value}))
    assert evaluate_hil(invalid, "0.2.0-dev", baseline).verdict == verdict
    assert (
        evaluate_hil(
            replace(capture, readback={"app.bin": "wrong"}), "0.2.0-dev", baseline
        ).verdict
        == "FAIL"
    )
    assert (
        evaluate_hil(replace(capture, readback={}), "0.2.0-dev", baseline).verdict
        == "ERROR"
    )
