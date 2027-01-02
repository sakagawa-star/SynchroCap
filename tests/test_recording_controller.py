"""Tests for bug-017: recording can be started again after a failed start.

No real camera. The IC4 library is never initialized and ffmpeg is never run.
"""

import time
from pathlib import Path
from unittest.mock import DEFAULT, MagicMock

import imagingcontrol4 as ic4
import pytest

import recording_controller
from recording_controller import RecordingController, RecordingState


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_grabber(ptp_status: str = "Slave") -> MagicMock:
    """Fake Grabber that passes the isinstance check in prepare()."""
    grabber = MagicMock(spec=ic4.Grabber)
    grabber.is_device_valid = True
    grabber.is_streaming = False
    grabber.device_info = MagicMock(serial="00000000")
    grabber.device_property_map = MagicMock()
    grabber.device_property_map.get_value_str.return_value = ptp_status
    # feat-028: prepare() also reads ExposureAuto; the others use return_value
    grabber.device_property_map.get_value_str.side_effect = (
        lambda prop: "Off" if prop == ic4.PropId.EXPOSURE_AUTO else DEFAULT)
    grabber.device_property_map.get_value_int.side_effect = (
        lambda prop: time.time_ns()
        if prop == ic4.PropId.TIMESTAMP_LATCH_VALUE
        else 640)
    grabber.device_property_map.get_value_float.return_value = 30.0
    return grabber


def _make_controller(states: list) -> RecordingController:
    return RecordingController(
        on_state_changed=lambda state, message: states.append(state)
    )


def _prepare(controller: RecordingController, grabbers: list) -> bool:
    slots = [{"grabber": g} for g in grabbers]
    return controller.prepare(slots, start_delay_s=1.0, duration_s=1.0)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # prepare() creates captures/ in the working directory
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(RecordingController, "PTP_SLAVE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(RecordingController, "PTP_POLL_INTERVAL_S", 0.01)
    monkeypatch.setattr(
        recording_controller.subprocess,
        "Popen",
        MagicMock(side_effect=OSError("no ffmpeg")),
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "path, message",
    [
        ("output_dir", "Failed to create output directory"),
        ("no_camera", "No valid cameras found"),
        ("ptp_timeout", "PTP synchronization failed"),
        ("schedule", "Failed to get camera parameters"),
        ("setup", "Failed to start ffmpeg"),
    ],
)
def test_failed_prepare_returns_to_idle(
    path: str, message: str, tmp_path: Path
) -> None:
    grabber = _make_grabber("Master" if path == "ptp_timeout" else "Slave")
    grabbers = [] if path == "no_camera" else [grabber]
    if path == "output_dir":
        # A file in place of the directory makes mkdir fail
        (tmp_path / "captures").write_text("")
    if path == "schedule":
        grabber.device_property_map.get_value_int.side_effect = (
            ic4.IC4Exception(ic4.ErrorCode.Internal, "read failed")
        )
    states: list = []
    controller = _make_controller(states)

    assert _prepare(controller, grabbers) is False

    assert controller.get_state() == RecordingState.IDLE
    assert message in controller.get_error_message()
    assert states[-1] == RecordingState.ERROR


def test_prepare_succeeds_after_ptp_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        RecordingController, "_calculate_and_schedule", lambda self: True
    )
    monkeypatch.setattr(
        RecordingController, "_setup_recording", lambda self: True
    )
    grabber = _make_grabber("Master")
    controller = _make_controller([])
    assert _prepare(controller, [grabber]) is False

    grabber.device_property_map.get_value_str.return_value = "Slave"

    assert _prepare(controller, [grabber]) is True
    assert controller.get_state() == RecordingState.SCHEDULED


def test_prepare_while_recording_stays_rejected() -> None:
    controller = _make_controller([])
    controller._state = RecordingState.RECORDING

    for _ in range(2):
        assert _prepare(controller, [_make_grabber()]) is False
        assert controller.get_error_message() == "Recording is already in progress"
        assert controller.get_state() != RecordingState.IDLE
