"""Tests for feat-026: the seconds shown in the Status field.

The numbers in the docstrings are those of the table in design.md 9.1.
No real camera. The IC4 library is never initialized and ffmpeg is never run.
"""

import functools
from unittest.mock import MagicMock, call

import pytest

import recording_controller
from recording_controller import RecordingController, RecordingState
from ui_multi_view import MultiViewWidget, format_recording_time


@pytest.fixture
def _fixed_monotonic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recording_controller.time, "monotonic", lambda: 100.0)


@pytest.mark.parametrize(
    "elapsed_s, duration_s, expected",
    [
        (-9.7, 30, "Starts in 10 sec"),
        (-1.0, 30, "Starts in 1 sec"),
        (-0.01, 30, "Starts in 1 sec"),
        (0.0, 30, "Recording 0 / 30 sec"),
        (12.9, 30, "Recording 12 / 30 sec"),
        (30.4, 30, "Recording 30 / 30 sec"),
        (3599.9, 3600, "Recording 3599 / 3600 sec"),
    ],
)
def test_format_recording_time(
    elapsed_s: float, duration_s: int, expected: str
) -> None:
    """#1"""
    assert format_recording_time(elapsed_s, duration_s) == expected


def test_elapsed_before_start(_fixed_monotonic: None) -> None:
    """#2"""
    controller = RecordingController()
    controller._start_monotonic = 110.0

    assert controller.get_elapsed_s() == -10.0


def test_elapsed_after_start(_fixed_monotonic: None) -> None:
    """#3"""
    controller = RecordingController()
    controller._start_monotonic = 88.0

    assert controller.get_elapsed_s() == 12.0


def test_schedule_sets_start_monotonic(_fixed_monotonic: None) -> None:
    """#4"""
    controller = RecordingController()
    controller._slots = []
    controller._start_delay_s = 10.0

    assert controller._calculate_and_schedule() is True

    assert controller._start_monotonic == 110.0


def test_recording_state_starts_timer() -> None:
    """#5"""
    stub = MagicMock()

    MultiViewWidget._update_recording_ui(
        stub, RecordingState.RECORDING, "Recording...")

    stub._update_recording_time.assert_called_once_with()
    stub._rec_time_timer.start.assert_called_once_with()
    stub.rec_status_label.setText.assert_not_called()


def test_stopping_state_stops_timer() -> None:
    """#6"""
    stub = MagicMock()

    MultiViewWidget._update_recording_ui(
        stub, RecordingState.STOPPING, "Finalizing...")

    stub._rec_time_timer.stop.assert_called_once_with()
    stub.rec_status_label.setText.assert_called_once_with("Finalizing...")
    stub._rec_time_timer.start.assert_not_called()


@pytest.mark.parametrize(
    "state, message",
    [
        (RecordingState.IDLE, "Recording complete"),
        (RecordingState.ERROR, "failed"),
    ],
)
def test_end_states_stop_timer(state: RecordingState, message: str) -> None:
    """#7"""
    stub = MagicMock()

    MultiViewWidget._update_recording_ui(stub, state, message)

    stub._rec_time_timer.stop.assert_called_once_with()
    stub._on_recording_finished.assert_called_once_with()


def test_stop_request_stops_timer_before_text() -> None:
    """#8"""
    stub = MagicMock()

    MultiViewWidget.request_recording_stop(stub)

    stub._rec_time_timer.stop.assert_called_once_with()
    calls = stub.mock_calls
    assert calls.index(call._rec_time_timer.stop()) < calls.index(
        call.rec_status_label.setText("Stopping..."))


def test_update_recording_time() -> None:
    """#9"""
    stub = MagicMock()
    stub._recording_controller.get_elapsed_s.return_value = 12.3
    stub.rec_duration_sec.value.return_value = 30

    MultiViewWidget._update_recording_time(stub)

    stub.rec_status_label.setText.assert_called_once_with(
        "Recording 12 / 30 sec")


def test_late_preparation_shows_elapsed_seconds() -> None:
    """#10"""
    stub = MagicMock()
    stub._rec_time_timer = MagicMock()
    stub._recording_controller.get_elapsed_s.return_value = 2.3
    stub.rec_duration_sec.value.return_value = 30
    stub._update_recording_time = functools.partial(
        MultiViewWidget._update_recording_time, stub)

    MultiViewWidget._update_recording_ui(
        stub, RecordingState.RECORDING, "Recording...")

    assert stub.rec_status_label.setText.call_args_list == [
        call("Recording 2 / 30 sec")]
