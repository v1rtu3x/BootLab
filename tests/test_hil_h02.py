from __future__ import annotations

import importlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from bootlab.backends.hil_config import HilBoardConfig
from bootlab.backends.hil_transport import HilTransportError
from bootlab.backends.stm32_hil import BootObservation, FirmwareBaseline


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "scripts/hil")
    )
    h02 = importlib.import_module("run_h02")
    transport = MagicMock()
    transport.config = HilBoardConfig.model_validate(
        {
            "board_alias": "test",
            "serial_ports": ["/dev/ttyACM0"],
            "probe_allowlist": ["0123456789ABCDEF01234567"],
        }
    )
    v1, v2 = [
        FirmwareBaseline(
            str(i), "v2.5.0", {h02.BOOT: b"boot", h02.APP: bytes([i])}, {}, b"", b""
        )
        for i in (1, 2)
    ]
    obs = [
        BootObservation(
            str(n), "time", "v2.5.0", "bootlab-hil-m7", f"{v}.0.0", str(v), "pass", 1
        )
        for n, v in enumerate((1, 1, 2, 1))
    ]
    monkeypatch.setattr(h02, "check_rdp", lambda _: "level 0")
    monkeypatch.setattr(h02, "observe", MagicMock(side_effect=obs))
    monkeypatch.setattr(h02, "request_trial", MagicMock())
    return h02, transport, v1, v2


@pytest.mark.parametrize(
    "failure", [None, "wrong baseline", "staged mismatch", "no restore"]
)
def test_h02_stages_only_secondary_and_checks_restore(rig, tmp_path, failure):
    h02, transport, v1, v2 = rig
    v1_app, v2_app = v1.image_hashes[h02.APP], v2.image_hashes[h02.APP]
    transport.readback_digest.side_effect = [
        v1.image_hashes[h02.BOOT],
        "wrong" if failure == "wrong baseline" else v1_app,
        "wrong" if failure == "staged mismatch" else v2_app,
        v2_app,
        "wrong" if failure == "no restore" else v1_app,
    ]
    details = {}
    if failure:
        with pytest.raises(HilTransportError, match="digest|primary"):
            h02.run_case(transport, v1, v2, tmp_path, details)
    else:
        h02.run_case(transport, v1, v2, tmp_path, details)
        assert details["restored_primary_sha256"] == v1_app
    if failure == "wrong baseline":
        transport.st_flash.assert_not_called()
    else:
        erase, write = [call.args for call in transport.st_flash.call_args_list]
        assert erase == ("erase", "0x8100000", "0x80000")
        assert write[0] == "write" and write[-1] == "0x8100000"
    if failure in {"wrong baseline", "staged mismatch"}:
        h02.request_trial.assert_not_called()
    else:
        assert h02.request_trial.call_args.args[1] == "1"


def test_debugger_preamble_does_not_mask_prior_application_events(rig):
    h02, *_ = rig
    boot = b"*** Booting MCUboot v2.5.0 ***\r\n"
    session = "a" * 32
    app = (
        "HIL_BANNER name=bootlab-hil-m7 version=1.0.0 build=abcdef123456\n"
        "HIL_SELF_TEST status=pass\n"
        f"HIL_OBSERVATION session={session} name=bootlab-hil-m7 version=1.0.0 "
        "build=abcdef123456 self_test=pass reset_status=0 reset_flags=0x00000003\n"
    ).encode()
    assert h02.parse_reset_capture(boot + boot + app, session).session_id == session
    with pytest.raises(HilTransportError, match="duplicate"):
        h02.parse_reset_capture(boot + app + boot + app, session)


def test_already_staged_trial_does_not_erase_or_write(rig, tmp_path):
    h02, transport, v1, v2 = rig
    v1_app, v2_app = v1.image_hashes[h02.APP], v2.image_hashes[h02.APP]
    transport.readback_digest.side_effect = [
        v1.image_hashes[h02.BOOT],
        v1_app,
        v2_app,
        v2_app,
        v1_app,
    ]
    h02.run_case(transport, v1, v2, tmp_path, {}, stage=False)
    transport.st_flash.assert_not_called()
