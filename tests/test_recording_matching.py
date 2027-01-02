"""Tests for feat-028: matching the images of all cameras while recording.

The numbers in the docstrings are those of the table in design.md 9.1.
No real camera. The IC4 library is never initialized and neither ffmpeg
nor ffprobe is run.
"""

import csv
import importlib.util
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import imagingcontrol4 as ic4
import numpy as np
import pytest

import recording_controller
from frame_matcher import FrameMatcher
from recording_controller import (
    OutputFormat,
    RecordingController,
    RecordingState,
)


TOOL_PATH = (Path(__file__).resolve().parent.parent
             / "tools" / "check_csv_continuity.py")

FPS = 30.0
EXPECTED = 30
INTERVAL_NS = 33_333_000
FIXED_DELAY_NS = 2_170_000
FRAME_SIDE = 8
FRAME_BYTES = FRAME_SIDE * FRAME_SIDE
TIMEOUT_S = 10.0

CAM1 = "00000000"
CAM2 = "00000001"


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeBuffer:
    """Image of the instant `number` (0-based), filled with number + 1."""

    def __init__(self, number: int, timestamp_ns: int) -> None:
        self.number = number
        self.meta_data = MagicMock(
            device_frame_number=number + 1, device_timestamp_ns=timestamp_ns)
        self.released = False

    def numpy_wrap(self) -> np.ndarray:
        return np.full(
            (FRAME_SIDE, FRAME_SIDE), _value(self.number), dtype=np.uint8)

    def release(self) -> None:
        self.released = True


class FakeSink:
    """Gives the images of the instants in `numbers`, in this order.

    With a period, one image becomes available every `period_s` seconds.
    """

    def __init__(self, controller: RecordingController) -> None:
        self.controller = controller
        self.numbers = list(range(EXPECTED))
        self.exposure_us = 10_000.0
        self.period_s = 0.0
        self.on_pop = None  # (count of images handed out) -> None
        self.buffers: list = []
        self._first_pop = None

    def alloc_and_queue_buffers(self, count: int) -> None:
        pass

    def timestamp(self, number: int) -> int:
        return (self.controller._host_target_ns + number * INTERVAL_NS
                + int(self.exposure_us * 1000) + FIXED_DELAY_NS)

    def try_pop_output_buffer(self):
        count = len(self.buffers)
        if count >= len(self.numbers):
            return None
        if self.period_s:
            if self._first_pop is None:
                self._first_pop = time.monotonic()
            if time.monotonic() < self._first_pop + count * self.period_s:
                return None
        number = self.numbers[count]
        buf = FakeBuffer(number, self.timestamp(number))
        self.buffers.append(buf)
        if self.on_pop is not None:
            self.on_pop(len(self.buffers))
        return buf


class FakeStdin:

    def __init__(self) -> None:
        self.frames: list = []   # the data of every successful write()
        self.times: list = []    # time.monotonic() of every successful write()
        self.on_write = None     # (number of the write(), from 1) -> None
        self.writes = 0
        self.closed = False

    def write(self, data: bytes) -> None:
        self.writes += 1
        if self.on_write is not None:
            self.on_write(self.writes)
        self.frames.append(bytes(data))
        self.times.append(time.monotonic())

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class FakeFfmpeg:

    def __init__(self) -> None:
        self.stdin = FakeStdin()
        self.dies_after = None  # poll() returns 1 after this many writes

    def poll(self):
        if self.dies_after is not None and self.stdin.writes >= self.dies_after:
            return 1
        return None

    def wait(self, timeout=None) -> int:
        return 0


class Recording:
    """RecordingController with fake cameras, sinks and ffmpeg processes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch,
                 cameras: int = 2) -> None:
        self.idle = threading.Event()
        self.controller = RecordingController(on_state_changed=self._on_state)
        self.grabbers = [_make_grabber(f"{i:08}") for i in range(cameras)]
        self.sinks = [FakeSink(self.controller) for _ in range(cameras)]
        self.ffmpegs = [FakeFfmpeg() for _ in range(cameras)]
        sinks = iter(self.sinks)
        ffmpegs = iter(self.ffmpegs)
        monkeypatch.setattr(
            recording_controller.ic4, "QueueSink",
            lambda *args, **kwargs: next(sinks))
        monkeypatch.setattr(
            recording_controller.subprocess, "Popen",
            lambda *args, **kwargs: next(ffmpegs))
        self.controller._count_mp4_frames = self._recorded_count

    def _recorded_count(self, path: Path, timeout_s: float) -> int:
        for slot in self.controller._slots:
            if slot.output_path == path:
                return slot.frame_count
        raise AssertionError(f"unknown file: {path}")

    def _on_state(self, state: RecordingState, message: str) -> None:
        if state == RecordingState.IDLE:
            self.idle.set()

    def set_exposure(self, index: int, exposure_us: float) -> None:
        self.sinks[index].exposure_us = exposure_us
        prop_map = self.grabbers[index].device_property_map
        prop_map.get_value_float.side_effect = (
            lambda prop: exposure_us
            if prop == ic4.PropId.EXPOSURE_TIME else FPS)

    def prepare(self, output_format: OutputFormat = OutputFormat.MP4,
                duration_s: float = 1.0, start_delay_s: float = 0.0,
                fps: tuple = ()) -> bool:
        rates = fps or (FPS,) * len(self.grabbers)
        return self.controller.prepare(
            [{"grabber": g, "trigger_interval_fps": rate}
             for g, rate in zip(self.grabbers, rates)],
            start_delay_s=start_delay_s,
            duration_s=duration_s,
            output_format=output_format,
        )

    def start(self) -> None:
        self.output_dir = self.controller.get_output_dir()
        self.start_ns = self.controller._host_target_ns
        self.slots = list(self.controller._slots)
        assert self.controller.start()

    def wait_idle(self) -> None:
        assert self.idle.wait(TIMEOUT_S), "recording did not finish"
        assert self.controller.get_state() == RecordingState.IDLE

    def run(self, **kwargs) -> None:
        assert self.prepare(**kwargs)
        self.start()
        self.wait_idle()

    def video(self, index: int) -> list:
        """The value of every image written to ffmpeg."""
        frames = self.ffmpegs[index].stdin.frames
        for frame in frames:
            assert len(frame) == FRAME_BYTES
            assert frame == frame[:1] * FRAME_BYTES
        return [frame[0] for frame in frames]

    def rows(self, index: int) -> list:
        """CSV rows without the header."""
        with open(self.output_dir / f"cam{index:08}.csv", newline="") as f:
            rows = list(csv.reader(f))
        assert rows[0] == ["frame_number", "device_timestamp_ns", "filled"]
        return rows[1:]

    def expected_rows(self, index: int, count: int = EXPECTED,
                      filled: tuple = ()) -> list:
        """Rows of a correct recording. The instants in `filled` are filled."""
        sink = self.sinks[index]
        delay = int(sink.exposure_us * 1000) + FIXED_DELAY_NS
        return [
            [f"{n + 1:05}", str(self.start_ns + n * INTERVAL_NS + delay),
             "1" if n in filled else "0"]
            for n in range(count)]

    def all_released(self) -> bool:
        return all(buf.released for sink in self.sinks for buf in sink.buffers)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _value(number: int) -> int:
    return (number + 1) % 256


def _make_grabber(serial: str) -> MagicMock:
    """Fake Grabber that passes the isinstance check in prepare()."""
    grabber = MagicMock(spec=ic4.Grabber)
    grabber.is_device_valid = True
    grabber.is_streaming = False
    grabber.device_info = MagicMock(serial=serial)
    grabber.device_property_map = MagicMock()
    grabber.device_property_map.get_value_str.side_effect = (
        lambda prop: "Off" if prop == ic4.PropId.EXPOSURE_AUTO else "Slave")
    # As a real camera, keep the time of the latch, not of the read: a garbage
    # collection between the two must not look like a clock offset
    latched = [0]

    def set_value(prop, value) -> None:
        if prop == ic4.PropId.TIMESTAMP_LATCH:
            latched[0] = time.time_ns()

    grabber.device_property_map.set_value.side_effect = set_value
    grabber.device_property_map.get_value_int.side_effect = (
        lambda prop: latched[0]
        if prop == ic4.PropId.TIMESTAMP_LATCH_VALUE
        else FRAME_SIDE)
    grabber.device_property_map.get_value_float.side_effect = (
        lambda prop: 10_000.0 if prop == ic4.PropId.EXPOSURE_TIME else FPS)
    return grabber


def _wait_until(condition, message: str) -> None:
    deadline = time.monotonic() + TIMEOUT_S
    while not condition():
        assert time.monotonic() < deadline, message
        time.sleep(0.005)


def _patch_next_group(monkeypatch: pytest.MonkeyPatch, before) -> list:
    """Call before(matcher, call number) in every next_group().

    Returns the list of the groups that next_group() returned.
    """
    groups: list = []
    calls = [0]

    class PatchedMatcher(FrameMatcher):
        def next_group(self, now_ns, wall_ns, drained):
            calls[0] += 1
            before(self, calls[0])
            group = super().next_group(now_ns, wall_ns, drained)
            if group is not None:
                groups.append(group)
            return group

    monkeypatch.setattr(recording_controller, "FrameMatcher", PatchedMatcher)
    return groups


def _record_with_three_frames_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> Recording:
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = [n for n in range(EXPECTED) if n not in (10, 11, 12)]
    rec.run()
    return rec


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # prepare() creates captures/ in the working directory
    monkeypatch.chdir(tmp_path)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pop_limit", [10, 100])
def test_normal_recording(
    monkeypatch: pytest.MonkeyPatch, pop_limit: int
) -> None:
    """#20"""
    # With 100, the 5 extra images are taken out too and must be given back
    monkeypatch.setattr(RecordingController, "MATCH_POP_LIMIT", pop_limit)
    rec = Recording(monkeypatch)
    for sink in rec.sinks:
        sink.numbers = list(range(EXPECTED + 5))
    rec.run()

    assert rec.controller.get_problems() == []
    for i in range(2):
        assert rec.slots[i].frame_count == EXPECTED
        assert rec.video(i) == [_value(n) for n in range(EXPECTED)]
        assert rec.rows(i) == rec.expected_rows(i)
    assert rec.all_released()


def test_three_frames_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """#21"""
    rec = _record_with_three_frames_missing(monkeypatch)

    expected = [_value(n) for n in range(EXPECTED)]
    assert rec.video(1) == expected
    expected[10:13] = [_value(9)] * 3
    assert rec.video(0) == expected
    assert rec.rows(0) == rec.expected_rows(0, filled=(10, 11, 12))
    assert rec.rows(1) == rec.expected_rows(1)
    assert rec.controller.get_problems() == [
        f"{CAM1}: 3 of 30 frames did not arrive and were filled"]
    assert rec.all_released()


def test_first_two_frames_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """#22"""
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = list(range(2, EXPECTED))
    rec.run()

    assert rec.video(0) == [0, 0] + [_value(n) for n in range(2, EXPECTED)]
    assert rec.rows(0) == rec.expected_rows(0, filled=(0, 1))
    assert rec.controller.get_problems() == [
        f"{CAM1}: 2 of 30 frames did not arrive and were filled"]


def test_no_frame_from_one_camera(monkeypatch: pytest.MonkeyPatch) -> None:
    """#23"""
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = []
    rec.run()

    assert rec.video(0) == [0] * EXPECTED
    assert rec.video(1) == [_value(n) for n in range(EXPECTED)]
    assert rec.rows(0) == rec.expected_rows(0, filled=tuple(range(EXPECTED)))
    assert rec.controller.get_problems() == [
        f"{CAM1}: 30 of 30 frames did not arrive and were filled"]


def test_different_exposure_times(monkeypatch: pytest.MonkeyPatch) -> None:
    """#24"""
    rec = Recording(monkeypatch)
    rec.set_exposure(0, 5_000.0)
    rec.set_exposure(1, 10_000.0)
    rec.run()

    assert rec.controller.get_problems() == []
    for i in range(2):
        assert rec.video(i) == [_value(n) for n in range(EXPECTED)]
        assert rec.rows(i) == rec.expected_rows(i)


@pytest.mark.parametrize("how", ["write", "poll"])
def test_one_ffmpeg_dies(
    monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """#25"""
    rec = Recording(monkeypatch)
    for sink in rec.sinks:
        sink.period_s = 0.01

    def fail(number: int) -> None:
        if number == 5:
            raise BrokenPipeError("write failed")

    if how == "write":
        rec.ffmpegs[0].stdin.on_write = fail
    else:
        rec.ffmpegs[0].dies_after = 5
    rec.run()

    problems = rec.controller.get_problems()
    assert len(problems) == 1, problems
    assert problems[0].startswith(f"{CAM1}: ")
    assert ("failed to write video" if how == "write"
            else "ffmpeg stopped during recording") in problems[0]
    assert "only" in problems[0]
    assert rec.slots[1].frame_count == EXPECTED
    assert rec.slots[1].filled_count == 0
    assert rec.video(1) == [_value(n) for n in range(EXPECTED)]
    assert rec.rows(1) == rec.expected_rows(1)
    assert len(rec.rows(0)) == rec.slots[0].frame_count == len(rec.video(0))
    assert rec.all_released()


def test_failed_camera_stops_without_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#25a"""
    rec = Recording(monkeypatch)
    go = threading.Event()

    def fail(number: int) -> None:
        raise OSError("write failed")

    rec.ffmpegs[0].stdin.on_write = fail
    rec.ffmpegs[1].stdin.on_write = lambda number: go.wait(TIMEOUT_S)
    assert rec.prepare()
    rec.start()

    try:
        _wait_until(lambda: rec.grabbers[0].stream_stop.called,
                    "camera 1 did not stop")
        rec.grabbers[0].acquisition_stop.assert_called_once_with()
        rec.grabbers[0].stream_stop.assert_called_once_with()
        rec.grabbers[1].stream_stop.assert_not_called()
        assert rec.slots[1].frame_count == 0
    finally:
        go.set()
    rec.wait_idle()

    rec.grabbers[1].acquisition_stop.assert_called_once_with()
    rec.grabbers[1].stream_stop.assert_called_once_with()
    assert rec.slots[1].frame_count == EXPECTED
    assert rec.all_released()


def test_one_write_stalls(monkeypatch: pytest.MonkeyPatch) -> None:
    """#26"""
    rec = Recording(monkeypatch)
    for sink in rec.sinks:
        sink.period_s = 0.01
    stall_end: list = []

    def stall(number: int) -> None:
        if number == 5:
            time.sleep(1.5)
            stall_end.append(time.monotonic())

    rec.ffmpegs[0].stdin.on_write = stall
    rec.run()

    # Camera 2 wrote everything while camera 1 was still stalled
    assert len(rec.ffmpegs[1].stdin.times) == EXPECTED
    assert rec.ffmpegs[1].stdin.times[-1] < stall_end[0]
    assert rec.controller.get_problems() == []
    for i in range(2):
        assert rec.slots[i].filled_count == 0
        assert rec.video(i) == [_value(n) for n in range(EXPECTED)]
        assert rec.rows(i) == rec.expected_rows(i)


def test_stop_during_recording(monkeypatch: pytest.MonkeyPatch) -> None:
    """#27"""
    rec = Recording(monkeypatch)
    for sink in rec.sinks:
        sink.numbers = list(range(1800))
        sink.period_s = 0.005
    assert rec.prepare(duration_s=60.0)
    rec.start()
    _wait_until(lambda: all(s.frame_count >= 20 for s in rec.slots),
                "no frames recorded")

    rec.controller.request_stop()
    rec.wait_idle()

    count = rec.slots[0].frame_count
    assert 20 <= count < 1800
    for i in range(2):
        assert rec.slots[i].frame_count == count
        assert rec.video(i) == [_value(n) for n in range(count)]
        assert rec.rows(i) == rec.expected_rows(i, count)
    assert rec.controller.get_problems() == []
    assert rec.all_released()


def test_matching_stalls(monkeypatch: pytest.MonkeyPatch) -> None:
    """#27a"""
    total = 70
    rec = Recording(monkeypatch)
    for sink in rec.sinks:
        sink.numbers = list(range(10))
    stalled: list = []

    def stall(matcher: FrameMatcher, call: int) -> None:
        if not stalled and matcher._next_index == 10:
            stalled.append(call)
            for sink in rec.sinks:
                sink.numbers.extend(range(10, total))  # 60 images pile up
            time.sleep(2.0)

    _patch_next_group(monkeypatch, stall)
    rec.run(duration_s=total / FPS)

    assert stalled
    assert rec.controller.get_problems() == []
    for i in range(2):
        assert rec.slots[i].filled_count == 0
        assert rec.video(i) == [_value(n) for n in range(total)]
        assert rec.rows(i) == rec.expected_rows(i, total)
    assert rec.all_released()


def test_stop_while_filling(monkeypatch: pytest.MonkeyPatch) -> None:
    """#27b"""
    rec = Recording(monkeypatch)
    for sink in rec.sinks:
        sink.numbers = []

    def stop(matcher: FrameMatcher, call: int) -> None:
        if call == 5:
            rec.controller.request_stop()

    groups = _patch_next_group(monkeypatch, stop)
    assert rec.prepare(duration_s=60.0)
    # Start 10 s in the past: many instants are already overdue
    rec.controller._host_target_ns -= 10_000_000_000
    rec.start()
    rec.wait_idle()

    assert len(groups) == 5
    for i in range(2):
        assert rec.video(i) == [0] * 5
        assert rec.rows(i) == rec.expected_rows(i, 5, filled=tuple(range(5)))
    assert rec.controller.get_problems() == [
        f"{serial}: 5 of 5 frames did not arrive and were filled"
        for serial in (CAM1, CAM2)]


def test_stop_while_taking_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """#27c"""
    rec = Recording(monkeypatch)
    rec.sinks[0].on_pop = (
        lambda count: rec.controller.request_stop() if count == 3 else None)
    groups = _patch_next_group(monkeypatch, lambda matcher, call: None)
    rec.run()

    assert len(rec.sinks[0].buffers) >= 3
    assert groups == []
    assert rec.slots[0].frame_count == rec.slots[1].frame_count == 0
    assert rec.video(0) == rec.video(1) == []
    assert rec.rows(0) == rec.rows(1) == []
    assert rec.controller.get_problems() == []
    assert rec.all_released()


def _assert_refused(rec: Recording, message: str, **kwargs) -> None:
    assert rec.prepare(**kwargs) is False
    assert rec.controller.get_error_message() == message
    assert rec.controller.get_state() == RecordingState.IDLE


def _finish_at_once(rec: Recording) -> None:
    rec.controller.request_stop()
    rec.start()
    rec.wait_idle()


@pytest.mark.parametrize(
    "fps, message",
    [
        ((30.0, 40.0),
         f"Trigger intervals differ between cameras: "
         f"{CAM1} 30.0 fps, {CAM2} 40.0 fps"),
        ((201.0, 201.0),
         f"MP4 recording supports up to 200 fps: {CAM1}, {CAM2}"),
    ],
)
def test_refused_trigger_fps(
    monkeypatch: pytest.MonkeyPatch, fps: tuple, message: str
) -> None:
    """#28"""
    rec = Recording(monkeypatch)
    _assert_refused(rec, message, fps=fps, start_delay_s=60.0)

    assert rec.prepare(fps=(200.0, 200.0), start_delay_s=60.0) is True
    assert rec.controller._total_frames == 200
    _finish_at_once(rec)


@pytest.mark.parametrize("cameras", [(1,), (0, 1)])
def test_refused_auto_exposure(
    monkeypatch: pytest.MonkeyPatch, cameras: tuple
) -> None:
    """#28"""
    rec = Recording(monkeypatch)
    for i in cameras:
        prop_map = rec.grabbers[i].device_property_map
        prop_map.get_value_str.side_effect = (
            lambda prop: "Continuous"
            if prop == ic4.PropId.EXPOSURE_AUTO else "Slave")
    serials = ", ".join(f"{i:08}" for i in cameras)
    _assert_refused(
        rec, f"Auto exposure must be off for MP4 recording: {serials}",
        start_delay_s=60.0)

    for i in cameras:
        prop_map = rec.grabbers[i].device_property_map
        prop_map.get_value_str.side_effect = (
            lambda prop: "Off"
            if prop == ic4.PropId.EXPOSURE_AUTO else "Slave")
    assert rec.prepare(start_delay_s=60.0) is True
    _finish_at_once(rec)


@pytest.mark.parametrize("unreadable", ["ExposureAuto", "ExposureTime"])
def test_refused_unreadable_exposure(
    monkeypatch: pytest.MonkeyPatch, unreadable: str
) -> None:
    """#28"""
    rec = Recording(monkeypatch)
    error = ic4.IC4Exception(ic4.ErrorCode.Internal, "read failed")
    prop_map = rec.grabbers[1].device_property_map
    method = (prop_map.get_value_str if unreadable == "ExposureAuto"
              else prop_map.get_value_float)
    original = method.side_effect

    def read(prop):
        if prop == unreadable:
            raise error
        return original(prop)

    method.side_effect = read
    _assert_refused(
        rec, f"Failed to read the exposure of {CAM2}: {error}",
        start_delay_s=60.0)

    method.side_effect = original
    assert rec.prepare(start_delay_s=60.0) is True
    _finish_at_once(rec)


@pytest.mark.parametrize(
    "fps, auto",
    [((30.0, 40.0), "Off"), ((201.0, 201.0), "Off"),
     ((30.0, 30.0), "Continuous")],
)
def test_raw_is_not_refused(
    monkeypatch: pytest.MonkeyPatch, fps: tuple, auto: str
) -> None:
    """#28"""
    rec = Recording(monkeypatch)
    for grabber in rec.grabbers:
        grabber.device_property_map.get_value_str.side_effect = (
            lambda prop: auto
            if prop == ic4.PropId.EXPOSURE_AUTO else "Slave")

    assert rec.prepare(
        OutputFormat.RAW, fps=fps, start_delay_s=60.0) is True
    _finish_at_once(rec)


def test_raw_recording(monkeypatch: pytest.MonkeyPatch) -> None:
    """#29"""
    matcher = MagicMock()
    monkeypatch.setattr(recording_controller, "FrameMatcher", matcher)
    rec = Recording(monkeypatch)
    assert rec.prepare(OutputFormat.RAW)
    rec.start()
    names = [thread.name for thread in list(rec.controller._threads.values())]
    rec.wait_idle()

    assert "FrameMatcher" not in names
    matcher.assert_not_called()
    for serial in (CAM1, CAM2):
        with open(rec.output_dir / f"cam{serial}.csv", newline="") as f:
            rows = list(csv.reader(f))
        assert rows[0] == ["frame_number", "device_timestamp_ns"]
        assert len(rows) == 1 + EXPECTED
        assert all(len(row) == 2 for row in rows)


def test_matching_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """#30"""
    def fail(matcher: FrameMatcher, call: int) -> None:
        raise RuntimeError("broken matcher")

    rec = Recording(monkeypatch)
    _patch_next_group(monkeypatch, fail)
    rec.run()

    problems = rec.controller.get_problems()
    assert len(problems) == 2, problems
    for serial, problem in zip((CAM1, CAM2), problems):
        assert problem.startswith(f"{serial}: ")
        assert "frame matching stopped by an error: broken matcher" in problem
    for grabber in rec.grabbers:
        grabber.acquisition_stop.assert_called_once_with()
        grabber.stream_stop.assert_called_once_with()
    assert rec.all_released()


def test_csv_is_readable_by_the_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    """#31"""
    spec = importlib.util.spec_from_file_location(
        "check_csv_continuity", TOOL_PATH)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    rec = _record_with_three_frames_missing(monkeypatch)

    rows = tool.read_csv_rows(str(rec.output_dir / f"cam{CAM1}.csv"))

    assert len(rows) == EXPECTED
