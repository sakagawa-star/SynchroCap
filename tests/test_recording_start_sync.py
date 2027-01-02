"""Tests for bug-018: all cameras start recording at the same time.

The numbers in the docstrings are those of the table in investigation.md 5.1.
No real camera. The IC4 library is never initialized and ffmpeg is never run.
"""

from types import SimpleNamespace

import imagingcontrol4 as ic4
import pytest

import recording_controller
from recording_controller import RecordingController, RecordingSlot


MS = 1_000_000
SECOND = 1_000 * MS
START_DELAY_S = 5.0


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeClock:
    """True time, and the PC clock that can be set back from it."""

    def __init__(self) -> None:
        self.true_ns = 1_800_000_000 * SECOND
        self.pc_shift_ns = 0

    def time_ns(self) -> int:
        return self.true_ns + self.pc_shift_ns

    def advance(self, ms: float) -> None:
        self.true_ns += round(ms * MS)


class FakeCamera:
    """device_property_map of a camera whose clock is offset_ms from true time."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.offset_ms = 0.0
        self.travel_ms = 0.2
        self.reply_ms = 0.5
        self.reply_by_call: dict = {}   # latch number (from 1) -> reply time
        self.rewind_calls: set = set()  # latches during which the PC clock goes back
        self.failing_calls: set = set()
        self.latch_calls = 0
        self.latched_ns = 0
        self.scheduled: list = []

    def set_value(self, prop, value) -> None:
        if prop == ic4.PropId.ACTION_SCHEDULER_TIME:
            self.scheduled.append(value)
        if prop != ic4.PropId.TIMESTAMP_LATCH:
            return
        self.latch_calls += 1
        if self.latch_calls in self.failing_calls:
            raise ic4.IC4Exception(ic4.ErrorCode.Internal, "latch failed")
        self.clock.advance(self.travel_ms)
        self.latched_ns = self.clock.true_ns + round(self.offset_ms * MS)
        self.clock.advance(self.reply_by_call.get(self.latch_calls, self.reply_ms))
        if self.latch_calls in self.rewind_calls:
            self.clock.pc_shift_ns -= 10 * MS

    def get_value_int(self, prop) -> int:
        if prop == ic4.PropId.TIMESTAMP_LATCH_VALUE:
            return self.latched_ns
        return 640

    def get_value_float(self, prop) -> float:
        return 30.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _serial(index: int) -> str:
    return f"{index + 1:08}"


def _make_controller(cameras: list) -> RecordingController:
    controller = RecordingController()
    controller._slots = [
        RecordingSlot(
            serial=_serial(i),
            grabber=SimpleNamespace(device_property_map=camera),
        )
        for i, camera in enumerate(cameras)
    ]
    controller._start_delay_s = START_DELAY_S
    return controller


def _assert_same_start(controller: RecordingController, cameras: list) -> None:
    assert controller._calculate_and_schedule() is True
    assert [c.scheduled for c in cameras] == (
        [[controller._host_target_ns]] * len(cameras))


def _assert_refused(controller: RecordingController, cameras: list) -> str:
    assert controller._calculate_and_schedule() is False
    assert [c.scheduled for c in cameras] == [[]] * len(cameras)
    return controller.get_error_message()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(recording_controller.time, "time_ns", fake.time_ns)
    return fake


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_all_cameras_get_the_same_start(clock: FakeClock) -> None:
    """#1"""
    cameras = [FakeCamera(clock) for _ in range(8)]

    _assert_same_start(_make_controller(cameras), cameras)


def test_one_late_reply_does_not_move_the_start(clock: FakeClock) -> None:
    """#2"""
    cameras = [FakeCamera(clock) for _ in range(8)]
    cameras[4].reply_by_call = {1: 750.0}

    _assert_same_start(_make_controller(cameras), cameras)


@pytest.mark.parametrize("offset_ms", [5.0, -5.0], ids=["#3", "#4"])
def test_one_camera_off(clock: FakeClock, offset_ms: float) -> None:
    """#3, #4"""
    cameras = [FakeCamera(clock) for _ in range(8)]
    cameras[2].offset_ms = offset_ms

    message = _assert_refused(_make_controller(cameras), cameras)

    assert [_serial(i) for i in range(8) if _serial(i) in message] == [_serial(2)]


def test_all_cameras_off(clock: FakeClock) -> None:
    """#5"""
    cameras = [FakeCamera(clock) for _ in range(8)]
    for camera in cameras:
        camera.offset_ms = 37_000.0

    message = _assert_refused(_make_controller(cameras), cameras)

    for i in range(8):
        assert _serial(i) in message


def test_offset_within_limit(clock: FakeClock) -> None:
    """#6"""
    cameras = [FakeCamera(clock)]
    cameras[0].offset_ms = 0.5

    _assert_same_start(_make_controller(cameras), cameras)


def test_offset_over_limit(clock: FakeClock) -> None:
    """#7"""
    cameras = [FakeCamera(clock)]
    cameras[0].offset_ms = 1.2

    _assert_refused(_make_controller(cameras), cameras)


def test_opposite_offsets_within_limit(clock: FakeClock) -> None:
    """#7b"""
    cameras = [FakeCamera(clock) for _ in range(2)]
    cameras[0].offset_ms = 0.5
    cameras[1].offset_ms = -0.5
    cameras[1].travel_ms = 0.5
    cameras[1].reply_ms = 0.2

    _assert_same_start(_make_controller(cameras), cameras)


def test_every_reply_late(clock: FakeClock) -> None:
    """#8"""
    cameras = [FakeCamera(clock)]
    cameras[0].reply_ms = 750.0

    message = _assert_refused(_make_controller(cameras), cameras)

    assert _serial(0) in message


def test_one_latch_failure(clock: FakeClock) -> None:
    """#9"""
    cameras = [FakeCamera(clock)]
    cameras[0].failing_calls = {1}

    _assert_same_start(_make_controller(cameras), cameras)


def test_pc_clock_goes_back_once(clock: FakeClock) -> None:
    """#9b"""
    cameras = [FakeCamera(clock)]
    cameras[0].offset_ms = 5.0
    cameras[0].rewind_calls = {1}

    _assert_refused(_make_controller(cameras), cameras)


def test_pc_clock_goes_back_every_time(clock: FakeClock) -> None:
    """#9c"""
    cameras = [FakeCamera(clock)]
    cameras[0].rewind_calls = {1, 2, 3, 4, 5}

    message = _assert_refused(_make_controller(cameras), cameras)

    assert "could not read the clock" in message


def test_every_latch_failure(clock: FakeClock) -> None:
    """#10"""
    cameras = [FakeCamera(clock)]
    cameras[0].failing_calls = {1, 2, 3, 4, 5}

    message = _assert_refused(_make_controller(cameras), cameras)

    assert "could not read the clock" in message
    assert cameras[0].latch_calls == 5
