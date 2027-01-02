"""Tests for feat-027: checking the result of a recording.

The numbers in the docstrings are those of the table in design.md 9.1.
No real camera. The IC4 library is never initialized and neither ffmpeg
nor ffprobe is run.
"""

import builtins
import csv
import functools
import struct
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import imagingcontrol4 as ic4
import numpy as np
import pytest

import recording_controller
import ui_multi_view
from recording_controller import (
    OutputFormat,
    RecordingController,
    RecordingSlot,
    RecordingState,
)
from ui_multi_view import MultiViewWidget


FPS = 30.0
DURATION_S = 1.0
EXPECTED = 30  # DURATION_S * FPS
FRAME_SIDE = 8
FRAME_BYTES = FRAME_SIDE * FRAME_SIDE
IDLE_TIMEOUT_S = 10.0

CAM1 = "00000000"
CAM2 = "00000001"

BOTH_FORMATS = [OutputFormat.MP4, OutputFormat.RAW]


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeBuffer:

    def __init__(self, number: int) -> None:
        self.meta_data = MagicMock(
            device_frame_number=number, device_timestamp_ns=number * 1000)
        self.released = False
        self.numpy_error = None

    def numpy_wrap(self) -> np.ndarray:
        if self.numpy_error is not None:
            raise self.numpy_error
        return np.zeros((FRAME_SIDE, FRAME_SIDE), dtype=np.uint8)

    def release(self) -> None:
        self.released = True


class BrokenMetaBuffer(FakeBuffer):
    """Buffer whose meta_data cannot be read."""

    @property
    def meta_data(self):
        raise RuntimeError("no meta data")

    @meta_data.setter
    def meta_data(self, value) -> None:
        pass


class FakeSink:
    """Gives the frames with the given numbers at once, then nothing."""

    def __init__(self) -> None:
        self.numbers = list(range(1, EXPECTED + 1))
        self.buffers: list = []  # buffers handed out
        self.make_buffer = FakeBuffer  # (number) -> FakeBuffer

    def alloc_and_queue_buffers(self, count: int) -> None:
        pass

    def try_pop_output_buffer(self):
        if len(self.buffers) >= len(self.numbers):
            return None
        buf = self.make_buffer(self.numbers[len(self.buffers)])
        self.buffers.append(buf)
        return buf


class FakeStdin:

    def __init__(self) -> None:
        self.written = 0
        self.writes = 0
        self.fail_at = 0  # the number of the write() that fails (0: never)
        self.error: type = OSError
        self.closed = False

    def write(self, data: bytes) -> None:
        self.writes += 1
        if self.writes == self.fail_at:
            raise self.error("write failed")
        self.written += len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class FakeFfmpeg:

    def __init__(self) -> None:
        self.stdin = FakeStdin()
        self.returncode = 0
        self.dies_after = None  # poll() returns 1 after this many writes

    def poll(self):
        if self.dies_after is not None and self.stdin.writes >= self.dies_after:
            return 1
        return None

    def wait(self, timeout=None) -> int:
        return self.returncode


class FileWrapper:
    """File whose flush() or close() can be made to fail."""

    def __init__(self, real, fail_flush_at: int = 0,
                 fail_close: bool = False) -> None:
        self.real = real
        self.fail_flush_at = fail_flush_at
        self.fail_close = fail_close
        self.flushes = 0

    def write(self, data):
        return self.real.write(data)

    def flush(self) -> None:
        self.flushes += 1
        if self.flushes == self.fail_flush_at:
            raise OSError("disk full")
        self.real.flush()

    def close(self) -> None:
        if self.fail_close:
            raise OSError("close failed")
        self.real.close()


class FailingWriter:
    """csv.writer whose second writerows() fails."""

    def __init__(self, real) -> None:
        self.real = real
        self.calls = 0

    def writerows(self, rows) -> None:
        self.calls += 1
        if self.calls == 2:
            raise OSError("disk full")
        self.real.writerows(rows)


class Recording:
    """RecordingController with fake cameras, sinks and ffmpeg processes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch,
                 cameras: int = 2) -> None:
        self.messages: list = []
        self.events: list = []
        self.idle = threading.Event()
        self.controller = RecordingController(on_state_changed=self._on_state)
        self.grabbers = [_make_grabber(f"{i:08}") for i in range(cameras)]
        for i, grabber in enumerate(self.grabbers):
            grabber.acquisition_stop.side_effect = functools.partial(
                self.events.append, f"stop{i}")
        self.new_devices()
        monkeypatch.setattr(
            recording_controller.ic4, "QueueSink",
            lambda *args, **kwargs: next(self._sink_iter))
        monkeypatch.setattr(
            recording_controller.subprocess, "Popen",
            lambda *args, **kwargs: next(self._ffmpeg_iter))
        # By default the MP4 file has as many frames as were recorded
        self.controller._count_mp4_frames = self._recorded_count

    def new_devices(self) -> None:
        self.sinks = [FakeSink() for _ in self.grabbers]
        self.ffmpegs = [FakeFfmpeg() for _ in self.grabbers]
        self._sink_iter = iter(self.sinks)
        self._ffmpeg_iter = iter(self.ffmpegs)

    def _recorded_count(self, path: Path, timeout_s: float) -> int:
        for slot in self.controller._slots:
            if slot.output_path == path:
                return slot.frame_count
        raise AssertionError(f"unknown file: {path}")

    def _on_state(self, state: RecordingState, message: str) -> None:
        if state == RecordingState.IDLE:
            self.messages.append(message)
            self.idle.set()

    def prepare(self, output_format: OutputFormat = OutputFormat.MP4,
                frames_per_file: int = 1000) -> bool:
        return self.controller.prepare(
            [{"grabber": g, "trigger_interval_fps": FPS}
             for g in self.grabbers],
            start_delay_s=0.0,
            duration_s=DURATION_S,
            output_format=output_format,
            frames_per_file=frames_per_file,
        )

    def finish(self) -> list:
        """Start the prepared recording, wait for its end, return the slots."""
        self.output_dir = self.controller.get_output_dir()
        slots = list(self.controller._slots)
        self.idle.clear()
        assert self.controller.start()
        assert self.idle.wait(IDLE_TIMEOUT_S), "recording did not finish"
        assert self.controller.get_state() == RecordingState.IDLE
        return slots

    def run(self, output_format: OutputFormat = OutputFormat.MP4,
            frames_per_file: int = 1000) -> list:
        assert self.prepare(output_format, frames_per_file)
        return self.finish()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_grabber(serial: str) -> MagicMock:
    """Fake Grabber that passes the isinstance check in prepare()."""
    grabber = MagicMock(spec=ic4.Grabber)
    grabber.is_device_valid = True
    grabber.is_streaming = False
    grabber.device_info = MagicMock(serial=serial)
    grabber.device_property_map = MagicMock()
    grabber.device_property_map.get_value_str.return_value = "Slave"
    grabber.device_property_map.get_value_int.side_effect = (
        lambda prop: time.time_ns()
        if prop == ic4.PropId.TIMESTAMP_LATCH_VALUE
        else FRAME_SIDE)
    grabber.device_property_map.get_value_float.return_value = FPS
    return grabber


def _csv_rows(output_dir: Path, serial: str) -> list:
    """CSV rows without the header."""
    with open(output_dir / f"cam{serial}.csv", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["frame_number", "device_timestamp_ns"]
    return rows[1:]


def _expected_rows(count: int) -> list:
    return [[f"{n:05}", str(n * 1000)] for n in range(1, count + 1)]


def _raw_frames(output_dir: Path, serial: str) -> int:
    """Count the frames in the Raw files of a camera."""
    frames = 0
    for path in sorted(output_dir.glob(f"cam{serial}_*.raw")):
        data = path.read_bytes()
        pos = 40
        while pos < len(data):
            magic, size, _, _ = struct.unpack_from("<4sIQq", data, pos)
            assert magic == recording_controller.FRAM_MAGIC
            pos += 24 + size
            assert pos <= len(data)
            frames += 1
    return frames


def _video_frames(rec: Recording, index: int,
                  output_format: OutputFormat) -> int:
    if output_format == OutputFormat.RAW:
        return _raw_frames(rec.output_dir, f"{index:08}")
    return rec.ffmpegs[index].stdin.written // FRAME_BYTES


def _only_problem_of_cam1(controller: RecordingController) -> str:
    """The problem line of camera 1, which must be the only one."""
    problems = controller.get_problems()
    assert len(problems) == 1, problems
    assert problems[0].startswith(f"{CAM1}: "), problems
    return problems[0][len(CAM1) + 2:]


def _patch_open(monkeypatch: pytest.MonkeyPatch, name: str, wrap) -> list:
    """Replace the file `name` opened by recording_controller with wrap(real)."""
    opened: list = []

    def fake_open(path, *args, **kwargs):
        real = builtins.open(path, *args, **kwargs)
        if Path(path).name != name:
            return real
        opened.append(real)
        return wrap(real)

    monkeypatch.setattr(recording_controller, "open", fake_open, raising=False)
    return opened


def _check_directly(frame_count: int, duration_s: float, fps: float = FPS,
                    stop_elapsed_s=None) -> list:
    """Call _check_frame_count() and return the problems of the slot."""
    controller = RecordingController()
    controller._duration_s = duration_s
    controller._stop_elapsed_s = stop_elapsed_s
    slot = RecordingSlot(
        serial=CAM1, grabber=MagicMock(), trigger_interval_fps=fps,
        frame_count=frame_count)
    controller._check_frame_count(slot)
    return slot.problems


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # prepare() creates captures/ in the working directory
    monkeypatch.chdir(tmp_path)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("output_format", BOTH_FORMATS)
def test_normal_recording(
    monkeypatch: pytest.MonkeyPatch, output_format: OutputFormat
) -> None:
    """#1"""
    rec = Recording(monkeypatch)
    slots = rec.run(output_format)

    assert rec.controller.get_problems() == []
    assert rec.messages == ["Recording complete"]
    for i, slot in enumerate(slots):
        assert slot.frame_count == EXPECTED
        assert _video_frames(rec, i, output_format) == EXPECTED
        assert _csv_rows(rec.output_dir, slot.serial) == _expected_rows(EXPECTED)


@pytest.mark.parametrize("output_format", BOTH_FORMATS)
def test_acquisition_start_failure(
    monkeypatch: pytest.MonkeyPatch, output_format: OutputFormat
) -> None:
    """#2"""
    rec = Recording(monkeypatch)
    rec.grabbers[0].acquisition_start.side_effect = ic4.IC4Exception(
        ic4.ErrorCode.Internal, "start failed")
    slots = rec.run(output_format)

    assert "failed to start acquisition" in _only_problem_of_cam1(rec.controller)
    assert slots[1].frame_count >= EXPECTED
    assert rec.messages == ["Recording finished with problems"]


def test_ffmpeg_stops_during_recording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#3"""
    rec = Recording(monkeypatch)
    rec.ffmpegs[0].dies_after = 5
    slots = rec.run()

    assert "ffmpeg stopped during recording" in _only_problem_of_cam1(
        rec.controller)
    assert slots[1].frame_count >= EXPECTED


@pytest.mark.parametrize("error", [BrokenPipeError, OSError])
def test_video_write_failure(
    monkeypatch: pytest.MonkeyPatch, error: type
) -> None:
    """#4"""
    rec = Recording(monkeypatch)
    rec.ffmpegs[0].stdin.fail_at = 5
    rec.ffmpegs[0].stdin.error = error
    slots = rec.run()

    assert "failed to write video" in _only_problem_of_cam1(rec.controller)
    assert _csv_rows(rec.output_dir, CAM1) == _expected_rows(4)
    assert len(rec.sinks[0].buffers) == 5
    assert all(buf.released for sink in rec.sinks for buf in sink.buffers)
    assert rec.events == ["stop0", "stop1"]
    assert slots[1].frame_count >= EXPECTED


@pytest.mark.parametrize("output_format", BOTH_FORMATS)
def test_unexpected_error_in_worker(
    monkeypatch: pytest.MonkeyPatch, output_format: OutputFormat
) -> None:
    """#5"""
    def make_buffer(number: int) -> FakeBuffer:
        buf = FakeBuffer(number)
        if number == 3:
            buf.numpy_error = RuntimeError("broken buffer")
        return buf

    rec = Recording(monkeypatch)
    rec.sinks[0].make_buffer = make_buffer
    slots = rec.run(output_format)

    assert "recording stopped by an error" in _only_problem_of_cam1(
        rec.controller)
    assert len(rec.sinks[0].buffers) == 3
    assert all(buf.released for buf in rec.sinks[0].buffers)
    rec.grabbers[0].acquisition_stop.assert_called_once_with()
    rec.grabbers[0].stream_stop.assert_called_once_with()
    assert slots[1].frame_count >= EXPECTED


@pytest.mark.parametrize("output_format", BOTH_FORMATS)
def test_csv_write_failure(
    monkeypatch: pytest.MonkeyPatch, output_format: OutputFormat
) -> None:
    """#6"""
    rec = Recording(monkeypatch)
    assert rec.prepare(output_format)
    slot = rec.controller._slots[0]
    slot.csv_writer = FailingWriter(slot.csv_writer)
    rec.finish()

    assert "failed to write CSV" in _only_problem_of_cam1(rec.controller)
    assert _csv_rows(rec.output_dir, CAM1) == _expected_rows(10)
    assert _video_frames(rec, 0, output_format) >= EXPECTED


def test_meta_data_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """#7"""
    rec = Recording(monkeypatch)
    rec.sinks[0].make_buffer = lambda number: (
        BrokenMetaBuffer(number) if number == 3 else FakeBuffer(number))
    rec.run()

    assert "failed to write CSV" in _only_problem_of_cam1(rec.controller)
    assert _video_frames(rec, 0, OutputFormat.MP4) >= EXPECTED
    rows = _csv_rows(rec.output_dir, CAM1)
    assert len(rows) <= 2
    assert rows == _expected_rows(len(rows))


def test_frame_number_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    """#8"""
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = [1, 2] + list(range(5, EXPECTED + 3))
    rec.run()

    assert _only_problem_of_cam1(rec.controller) == "2 frames are missing"


def test_frame_number_starts_late(monkeypatch: pytest.MonkeyPatch) -> None:
    """#9"""
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = list(range(4, EXPECTED + 4))
    rec.run()

    assert _only_problem_of_cam1(rec.controller) == "3 frames are missing"


def test_no_frame_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """#10"""
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = []
    rec.run()

    assert _only_problem_of_cam1(rec.controller) == (
        "only 0 of 30 frames were recorded")


def test_shortage_tolerance() -> None:
    """#11"""
    assert _check_directly(897, 30.0) == []
    assert _check_directly(896, 30.0) == [
        "only 896 of 900 frames were recorded"]


def test_shortage_after_stop_request() -> None:
    """#12"""
    assert _check_directly(0, 30.0, stop_elapsed_s=-5.0) == []
    assert _check_directly(0, 30.0, stop_elapsed_s=1.0) == []
    assert _check_directly(297, 30.0, stop_elapsed_s=11.0) == []
    assert _check_directly(296, 30.0, stop_elapsed_s=11.0) == [
        "only 296 of 300 frames were recorded"]


def test_shortage_at_one_fps() -> None:
    """#12a"""
    short = ["only 0 of 1 frames were recorded"]
    assert _check_directly(0, 1.0, fps=1.0) == short
    assert _check_directly(1, 1.0, fps=1.0) == []
    assert _check_directly(0, 1.0, fps=1.0, stop_elapsed_s=1.5) == short
    assert _check_directly(1, 1.0, fps=1.0, stop_elapsed_s=1.5) == []
    assert _check_directly(0, 1.0, fps=1.0, stop_elapsed_s=1.05) == []


@pytest.mark.parametrize("has_frames", [True, False])
def test_ffmpeg_exit_code(
    monkeypatch: pytest.MonkeyPatch, has_frames: bool
) -> None:
    """#13"""
    rec = Recording(monkeypatch)
    rec.ffmpegs[0].returncode = 1
    if not has_frames:
        rec.sinks[0].numbers = []
    rec.run()

    problem = _only_problem_of_cam1(rec.controller)
    assert ("ffmpeg exited with code 1" in problem) == has_frames


@pytest.mark.parametrize(
    "difference, expected",
    [
        (None, "the MP4 file could not be read"),
        (-1, "the MP4 file has 29 frames, but 30 were recorded"),
    ],
)
def test_mp4_frame_count_problem(
    monkeypatch: pytest.MonkeyPatch, difference, expected: str
) -> None:
    """#14"""
    rec = Recording(monkeypatch)

    def count(path: Path, timeout_s: float):
        recorded = rec._recorded_count(path, timeout_s)
        if path.name != f"cam{CAM1}.mp4":
            return recorded
        return None if difference is None else recorded + difference

    rec.controller._count_mp4_frames = count
    rec.run()

    assert _only_problem_of_cam1(rec.controller) == expected


@pytest.mark.parametrize(
    "outcome, expected",
    [
        ("906\n", 906),
        ("", None),
        (subprocess.TimeoutExpired("ffprobe", 5.0), None),
        (FileNotFoundError("ffprobe"), None),
    ],
)
def test_count_mp4_frames(
    monkeypatch: pytest.MonkeyPatch, outcome, expected
) -> None:
    """#15"""
    if isinstance(outcome, str):
        run = MagicMock(return_value=MagicMock(stdout=outcome))
    else:
        run = MagicMock(side_effect=outcome)
    monkeypatch.setattr(recording_controller.subprocess, "run", run)

    result = RecordingController()._count_mp4_frames(Path("a.mp4"), 5.0)

    assert result == expected
    run.assert_called_once()


def test_count_mp4_frames_without_time_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#15"""
    run = MagicMock()
    monkeypatch.setattr(recording_controller.subprocess, "run", run)

    assert RecordingController()._count_mp4_frames(Path("a.mp4"), 0) is None

    run.assert_not_called()


def test_mp4_check_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """#15a"""
    monkeypatch.setattr(RecordingController, "CHECK_TIMEOUT_S", 0.3)
    rec = Recording(monkeypatch, cameras=8)
    del rec.controller._count_mp4_frames  # use the real method

    def slow_run(*args, **kwargs):
        time.sleep(kwargs["timeout"])
        raise subprocess.TimeoutExpired("ffprobe", kwargs["timeout"])

    monkeypatch.setattr(recording_controller.subprocess, "run", slow_run)
    times: dict = {}
    on_state = rec.controller._on_state_changed

    def timed_on_state(state: RecordingState, message: str) -> None:
        # The check runs between these two notifications
        times[state] = time.monotonic()
        on_state(state, message)

    rec.controller._on_state_changed = timed_on_state
    rec.run()

    elapsed = times[RecordingState.IDLE] - times[RecordingState.STOPPING]
    assert 0.3 <= elapsed < 1.0
    assert rec.controller.get_problems() == [
        f"{i:08}: the MP4 file could not be read" for i in range(8)]


def test_raw_flush_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """#15b"""
    opened = _patch_open(
        monkeypatch, f"cam{CAM1}_000000.raw",
        lambda real: FileWrapper(real, fail_flush_at=5))
    rec = Recording(monkeypatch)
    rec.run(OutputFormat.RAW)

    assert len(opened) == 1
    assert "failed to write video" in _only_problem_of_cam1(rec.controller)
    assert _csv_rows(rec.output_dir, CAM1) == _expected_rows(4)
    assert all(buf.released for buf in rec.sinks[0].buffers)


def test_raw_close_failure_on_file_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#15c"""
    opened = _patch_open(
        monkeypatch, f"cam{CAM1}_000000.raw",
        lambda real: FileWrapper(real, fail_close=True))
    rec = Recording(monkeypatch)
    slots = rec.run(OutputFormat.RAW, frames_per_file=5)
    for real in opened:
        real.close()

    assert "failed to close raw file" in _only_problem_of_cam1(rec.controller)
    assert _csv_rows(rec.output_dir, CAM1) == _expected_rows(5)
    assert [p.name for p in rec.output_dir.glob(f"cam{CAM1}_*.raw")] == [
        f"cam{CAM1}_000000.raw"]
    assert all(buf.released for buf in rec.sinks[0].buffers)
    assert slots[1].frame_count >= EXPECTED
    assert _raw_frames(rec.output_dir, CAM2) >= EXPECTED


def test_csv_cannot_be_created(monkeypatch: pytest.MonkeyPatch) -> None:
    """#16"""
    rec = Recording(monkeypatch)

    def fail_open(path, *args, **kwargs):
        if Path(path).name == f"cam{CAM1}.csv":
            raise PermissionError("denied")
        return builtins.open(path, *args, **kwargs)

    monkeypatch.setattr(recording_controller, "open", fail_open, raising=False)

    assert rec.prepare() is False
    assert f"Failed to create CSV for {CAM1}" in rec.controller.get_error_message()
    assert rec.controller.get_state() == RecordingState.IDLE

    monkeypatch.delattr(recording_controller, "open")
    assert rec.prepare() is True
    rec.finish()


def test_csv_header_flush_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """#16a"""
    opened = _patch_open(
        monkeypatch, f"cam{CAM1}.csv",
        lambda real: FileWrapper(real, fail_flush_at=1))
    rec = Recording(monkeypatch)

    assert rec.prepare() is False
    assert f"Failed to create CSV for {CAM1}" in rec.controller.get_error_message()
    assert rec.controller.get_state() == RecordingState.IDLE
    for grabber in rec.grabbers:
        grabber.acquisition_start.assert_not_called()
    assert opened[0].closed

    monkeypatch.delattr(recording_controller, "open")
    assert rec.prepare() is True
    rec.finish()


def test_problems_are_cleared_by_next_recording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#17"""
    rec = Recording(monkeypatch)
    rec.sinks[0].numbers = []
    rec.run()
    assert rec.controller.get_problems()

    rec.new_devices()
    rec.run()

    assert rec.controller.get_problems() == []


@pytest.mark.parametrize(
    "problems",
    [
        [],
        [f"{CAM1}: 2 frames are missing",
         f"{CAM2}: the MP4 file could not be read"],
    ],
)
def test_problem_dialog(
    monkeypatch: pytest.MonkeyPatch, problems: list
) -> None:
    """#18"""
    parent = MagicMock()
    monkeypatch.setattr(ui_multi_view.QMessageBox, "warning", parent.warning)
    stub = MagicMock()
    stub._recording_controller.get_problems.return_value = problems
    stub._recording_controller.get_output_dir.return_value = Path(
        "captures/20270102-000000")
    stub._show_recording_problems = functools.partial(
        MultiViewWidget._show_recording_problems, stub)
    stub._on_recording_finished = parent.finished

    MultiViewWidget._update_recording_ui(
        stub, RecordingState.IDLE, "Recording complete")

    names = [name for name, _, _ in parent.mock_calls]
    if not problems:
        assert names == ["finished"]
        return
    assert names == ["warning", "finished"]
    _, title, text = parent.warning.call_args.args
    assert title == "Recording Problems"
    for line in problems:
        assert line in text
    assert "Folder: captures/20270102-000000" in text
