"""Tests for feat-025: closing the window during a recording.

The numbers in the docstrings are those of the table in design.md 9.1.
Changes made by feat-028 are commented with "feat-028 design.md 9.1".
No real camera. The IC4 library is never initialized by tests 1-15
and ffmpeg is never run.
"""

import csv
import functools
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import imagingcontrol4 as ic4
import numpy as np
import pytest

import mainwindow
import recording_controller
from mainwindow import MainWindow
from recording_controller import (
    OutputFormat,
    RecordingController,
    RecordingSlot,
    RecordingState,
)


SRC_DIR = Path(__file__).resolve().parent.parent / "src" / "synchroCap"

FRAME_SIDE = 8
FRAME_BYTES = FRAME_SIDE * FRAME_SIDE
STOP_TIMEOUT_S = 5.0

# The timestamp of frame n is start + (n - 1) * INTERVAL_NS + DELAY_NS
INTERVAL_NS = 33_333_000                # 30 fps, as set to the camera
EXPOSURE_US = 10_000.0
DELAY_NS = 10_000_000 + 2_170_000       # exposure time and the fixed delay

# Closes the real MainWindow while it believes a recording is running.
# argv[1:] are prepended to sys.path.
CLOSE_WHILE_RECORDING_SCRIPT = """
import sys
import threading

sys.path[:0] = sys.argv[1:]

import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

display_window = imagingcontrol4.pyside6.display._DisplayWindow
display_window._lazy_initialize = lambda self: False
display_window._render_now = lambda self, force=False: None

import main
import recording_controller
import ui_multi_view


def fake_request_stop(self):
    print("stop_requested", flush=True)
    threading.Timer(
        0.2,
        self._set_state,
        (recording_controller.RecordingState.IDLE, "Recording complete"),
    ).start()


recording_controller.RecordingController.request_stop = fake_request_stop
ui_multi_view.MultiViewWidget.resume_selected = (
    lambda self: print("resume_selected", flush=True))
QMessageBox.question = staticmethod(
    lambda *args, **kwargs: QMessageBox.StandardButton.Yes)


class ClosingMainWindow(main.MainWindow):

    _shown = False

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._shown:
            self._shown = True
            QTimer.singleShot(500, self._close_while_recording)

    def _close_while_recording(self):
        self.multi_view_widget._recording_active = True
        self.close()


main.MainWindow = ClosingMainWindow
main.main()
"""


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeBuffer:

    def __init__(self, number: int, timestamp_ns: int) -> None:
        self.meta_data = MagicMock(
            device_frame_number=number, device_timestamp_ns=timestamp_ns)

    def numpy_wrap(self) -> np.ndarray:
        return np.zeros((FRAME_SIDE, FRAME_SIDE), dtype=np.uint8)

    def release(self) -> None:
        pass


class FakeSink:
    """Endless stream of frames, or no frame at all."""

    def __init__(self, has_frames: bool,
                 controller: RecordingController) -> None:
        self.has_frames = has_frames
        self.controller = controller  # gives the start time of the recording
        self.count = 0

    def alloc_and_queue_buffers(self, count: int) -> None:
        pass

    def try_pop_output_buffer(self):
        if not self.has_frames:
            return None
        time.sleep(0.002)
        self.count += 1
        # feat-028 design.md 9.1
        return FakeBuffer(
            self.count,
            self.controller._host_target_ns
            + (self.count - 1) * INTERVAL_NS + DELAY_NS)


class FakeStdin:

    def __init__(self) -> None:
        self.written = 0
        self.closed = False

    def write(self, data: bytes) -> None:
        self.written += len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class FakeFfmpeg:
    """ffmpeg stand-in: wait() times out `timeouts` times, then returns."""

    def __init__(self) -> None:
        self.stdin = FakeStdin()
        self.timeouts = 0
        self.returncode = 0
        self.wait_calls = 0
        self.on_wait = None
        self.on_exit = None

    def poll(self):
        return None

    def wait(self, timeout=None) -> int:
        self.wait_calls += 1
        if self.on_wait is not None:
            self.on_wait()
        if self.wait_calls <= self.timeouts:
            raise subprocess.TimeoutExpired("ffmpeg", timeout)
        if self.on_exit is not None:
            self.on_exit()
        return self.returncode


class BrokenFlush:
    """File whose flush() fails."""

    def __init__(self, real) -> None:
        self.real = real

    def write(self, data):
        return self.real.write(data)

    def flush(self) -> None:
        raise OSError("disk full")

    def close(self) -> None:
        self.real.close()


class Recording:
    """RecordingController with fake cameras, sinks and ffmpeg processes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, cameras: int = 1,
                 has_frames: bool = True) -> None:
        self.events: list = []
        self.idle = threading.Event()
        self.controller = RecordingController(on_state_changed=self._on_state)
        self.sinks = [FakeSink(has_frames, self.controller)
                      for _ in range(cameras)]
        self.ffmpegs = [FakeFfmpeg() for _ in range(cameras)]
        self.grabbers = [_make_grabber(f"{i:08}") for i in range(cameras)]
        sinks = iter(self.sinks)
        ffmpegs = iter(self.ffmpegs)
        # The fake Popen below would also be used to start ffprobe
        self.controller._count_mp4_frames = self._recorded_count
        monkeypatch.setattr(
            recording_controller.ic4, "QueueSink",
            lambda *args, **kwargs: next(sinks))
        monkeypatch.setattr(
            recording_controller.subprocess, "Popen",
            lambda *args, **kwargs: next(ffmpegs))

    def _recorded_count(self, path: Path, timeout_s: float) -> int:
        for slot in self.controller._slots:
            if slot.output_path == path:
                return slot.frame_count
        raise AssertionError(f"unknown file: {path}")

    def _on_state(self, state: RecordingState, message: str) -> None:
        if state == RecordingState.IDLE:
            self.events.append("idle")
            self.idle.set()

    def prepare(self, output_format: OutputFormat, start_delay_s: float = 0.0,
                duration_s: float = 60.0) -> bool:
        return self.controller.prepare(
            # feat-028 design.md 9.1: the timestamps are at 30 fps
            [{"grabber": g, "trigger_interval_fps": 30.0}
             for g in self.grabbers],
            start_delay_s=start_delay_s,
            duration_s=duration_s,
            output_format=output_format,
        )

    def start(self, output_format: OutputFormat, start_delay_s: float = 0.0,
              duration_s: float = 60.0) -> list:
        """Start recording and return the RecordingSlots."""
        assert self.prepare(output_format, start_delay_s, duration_s)
        self.output_dir = self.controller._output_dir
        slots = list(self.controller._slots)
        assert self.controller.start()
        return slots

    def wait_idle(self) -> None:
        assert self.idle.wait(STOP_TIMEOUT_S), "recording did not finish"
        assert self.controller.get_state() == RecordingState.IDLE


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
    grabber.device_property_map.get_value_str.side_effect = (
        lambda prop: "Off" if prop == ic4.PropId.EXPOSURE_AUTO else "Slave")
    grabber.device_property_map.get_value_int.side_effect = (
        lambda prop: time.time_ns()
        if prop == ic4.PropId.TIMESTAMP_LATCH_VALUE
        else FRAME_SIDE)
    grabber.device_property_map.get_value_float.side_effect = (
        lambda prop: EXPOSURE_US if prop == ic4.PropId.EXPOSURE_TIME else 30.0)
    return grabber


def _wait_frames(slots: list, count: int) -> None:
    deadline = time.monotonic() + STOP_TIMEOUT_S
    while any(slot.frame_count < count for slot in slots):
        assert time.monotonic() < deadline, "no frames recorded"
        time.sleep(0.005)


def _csv_rows(output_dir: Path, serial: str,
              output_format: OutputFormat = OutputFormat.MP4) -> list:
    """CSV rows without the header."""
    with open(output_dir / f"cam{serial}.csv", newline="") as f:
        rows = list(csv.reader(f))
    header = ["frame_number", "device_timestamp_ns"]
    if output_format == OutputFormat.MP4:
        header.append("filled")  # feat-028 design.md 9.1
    assert rows[0] == header
    return rows[1:]


def _raw_frames(output_dir: Path, serial: str) -> int:
    """Count the frames, checking that every file is readable to its end."""
    frames = 0
    for path in sorted(output_dir.glob(f"cam{serial}_*.raw")):
        data = path.read_bytes()
        assert data[:4] == recording_controller.SRAW_MAGIC
        pos = 40
        while pos < len(data):
            magic, size, index, _ = struct.unpack_from("<4sIQq", data, pos)
            assert magic == recording_controller.FRAM_MAGIC
            assert size == FRAME_BYTES
            assert index == frames
            pos += 24 + size
            assert pos <= len(data)
            frames += 1
    return frames


def _make_close_stub(monkeypatch: pytest.MonkeyPatch,
                     answer) -> tuple:
    """Stand-in for the MainWindow instance in closeEvent, and the dialog."""
    stub = MagicMock()
    stub.grabber.is_streaming = False
    stub.grabber.is_device_valid = False
    stub._close_after_recording = False
    stub.multi_view_widget.is_recording_active.return_value = True
    stub._confirm_stop_recording = functools.partial(
        MainWindow._confirm_stop_recording, stub)
    question = MagicMock(return_value=answer)
    monkeypatch.setattr(mainwindow.QMessageBox, "question", question)
    return stub, question


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # prepare() creates captures/ in the working directory
    monkeypatch.chdir(tmp_path)


# ---------------------------------------------------------------------------
# Tests: RecordingController
# ---------------------------------------------------------------------------

def test_stop_raw_recording(monkeypatch: pytest.MonkeyPatch) -> None:
    """#1"""
    rec = Recording(monkeypatch)
    slots = rec.start(OutputFormat.RAW)
    _wait_frames(slots, 20)

    rec.controller.request_stop()
    rec.wait_idle()

    frames = _raw_frames(rec.output_dir, slots[0].serial)
    assert frames >= 20
    assert len(_csv_rows(rec.output_dir, slots[0].serial,
                         OutputFormat.RAW)) == frames


def test_stop_mp4_recording(monkeypatch: pytest.MonkeyPatch) -> None:
    """#2"""
    rec = Recording(monkeypatch)
    slots = rec.start(OutputFormat.MP4)
    _wait_frames(slots, 20)

    rec.controller.request_stop()
    rec.wait_idle()

    stdin = rec.ffmpegs[0].stdin
    rows = _csv_rows(rec.output_dir, slots[0].serial)
    assert len(rows) >= 20
    assert stdin.written == len(rows) * FRAME_BYTES
    assert stdin.closed


def test_stop_before_first_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    """#3"""
    rec = Recording(monkeypatch, has_frames=False)
    slots = rec.start(OutputFormat.MP4, start_delay_s=60.0)

    rec.controller.request_stop()
    rec.wait_idle()

    assert _csv_rows(rec.output_dir, slots[0].serial) == []
    assert rec.ffmpegs[0].stdin.written == 0


def test_stop_waits_until_ffmpeg_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#4"""
    monkeypatch.setattr(RecordingController, "FFMPEG_WAIT_TIMEOUT_S", 0.01)
    rec = Recording(monkeypatch)
    rec.ffmpegs[0].timeouts = 3
    rec.ffmpegs[0].on_exit = lambda: rec.events.append("exited")
    slots = rec.start(OutputFormat.MP4)
    _wait_frames(slots, 1)

    rec.controller.request_stop()
    rec.wait_idle()

    assert rec.events == ["exited", "idle"]
    assert rec.ffmpegs[0].wait_calls == 4


def test_stop_requested_during_finalizing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#5"""
    monkeypatch.setattr(RecordingController, "FFMPEG_WAIT_TIMEOUT_S", 0.01)
    rec = Recording(monkeypatch, cameras=2)
    first, second = rec.ffmpegs
    first.timeouts = 1
    first.on_exit = lambda: rec.events.append("exited1")
    second.on_wait = rec.controller.request_stop
    second.on_exit = lambda: rec.events.append("exited2")

    rec.start(OutputFormat.MP4, duration_s=0.2)
    rec.wait_idle()

    assert rec.events == ["exited1", "exited2", "idle"]


def test_cleanup_without_waiting_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#6"""
    monkeypatch.setattr(RecordingController, "FFMPEG_WAIT_TIMEOUT_S", 0.01)
    ffmpeg = FakeFfmpeg()
    ffmpeg.timeouts = 5  # ends even if the code keeps waiting
    controller = RecordingController()
    controller._slots = [RecordingSlot(
        serial="00000000",
        grabber=_make_grabber("00000000"),
        ffmpeg_proc=ffmpeg,
    )]

    controller._cleanup(wait_until_saved=False)

    assert ffmpeg.wait_calls == 1


def test_failed_prepare_does_not_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#7"""
    rec = Recording(monkeypatch)
    monkeypatch.setattr(
        recording_controller.subprocess, "Popen",
        MagicMock(side_effect=OSError("no ffmpeg")))
    cleanup = MagicMock()
    monkeypatch.setattr(rec.controller, "_cleanup", cleanup)

    assert rec.prepare(OutputFormat.MP4) is False

    cleanup.assert_called_once_with(wait_until_saved=False)


def test_ffmpeg_error_code_is_logged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """#8"""
    rec = Recording(monkeypatch)
    rec.ffmpegs[0].returncode = 1
    slots = rec.start(OutputFormat.MP4)
    _wait_frames(slots, 1)

    rec.controller.request_stop()
    rec.wait_idle()

    assert "ffmpeg exited with code 1" in capsys.readouterr().out


def test_raw_close_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """#9"""
    rec = Recording(monkeypatch, cameras=2)
    slots = rec.start(OutputFormat.RAW)
    _wait_frames(slots, 5)
    broken = BrokenFlush(slots[0].raw_file)
    slots[0].raw_file = broken

    rec.controller.request_stop()
    rec.wait_idle()
    broken.close()

    assert "failed to close raw file" in capsys.readouterr().out
    frames = _raw_frames(rec.output_dir, slots[1].serial)
    assert frames >= 5
    assert len(_csv_rows(rec.output_dir, slots[1].serial,
                         OutputFormat.RAW)) == frames


def test_csv_close_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """#10"""
    # Only the closing flush() must fail, not the periodic one
    monkeypatch.setattr(RecordingController, "CSV_FLUSH_INTERVAL", 10**9)
    rec = Recording(monkeypatch, cameras=2)
    slots = rec.start(OutputFormat.RAW)
    _wait_frames(slots, 5)
    broken = BrokenFlush(slots[0].csv_file)
    slots[0].csv_file = broken

    rec.controller.request_stop()
    rec.wait_idle()
    broken.close()

    assert "CSV close error" in capsys.readouterr().out
    frames = _raw_frames(rec.output_dir, slots[1].serial)
    assert frames >= 5
    assert len(_csv_rows(rec.output_dir, slots[1].serial,
                         OutputFormat.RAW)) == frames


def test_prepare_clears_stop_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#11"""
    rec = Recording(monkeypatch)
    rec.controller.request_stop()
    assert rec.controller._stop_event.is_set()

    assert rec.prepare(OutputFormat.RAW)

    assert not rec.controller._stop_event.is_set()


# ---------------------------------------------------------------------------
# Tests: closeEvent
# ---------------------------------------------------------------------------

def test_close_answer_no_keeps_recording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#12"""
    buttons = mainwindow.QMessageBox.StandardButton
    stub, question = _make_close_stub(monkeypatch, buttons.No)
    event = MagicMock()

    MainWindow.closeEvent(stub, event)

    question.assert_called_once_with(
        stub,
        "Recording in progress",
        "Recording is in progress. Stop recording and exit?\n"
        "Frames recorded so far will be saved.",
        buttons.Yes | buttons.No,
        buttons.No,
    )
    event.ignore.assert_called_once_with()
    stub.multi_view_widget.request_recording_stop.assert_not_called()
    stub.multi_view_widget.stop_all.assert_not_called()


def test_close_answer_yes_requests_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#13"""
    stub, _ = _make_close_stub(
        monkeypatch, mainwindow.QMessageBox.StandardButton.Yes)
    event = MagicMock()

    MainWindow.closeEvent(stub, event)

    event.ignore.assert_called_once_with()
    stub.multi_view_widget.request_recording_stop.assert_called_once_with()
    stub.multi_view_widget.stop_all.assert_not_called()


def test_close_again_while_stopping_does_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#14"""
    stub, question = _make_close_stub(
        monkeypatch, mainwindow.QMessageBox.StandardButton.Yes)
    MainWindow.closeEvent(stub, MagicMock())
    question.reset_mock()
    event = MagicMock()

    MainWindow.closeEvent(stub, event)

    question.assert_not_called()
    event.ignore.assert_called_once_with()
    stub.multi_view_widget.request_recording_stop.assert_called_once_with()
    stub.multi_view_widget.stop_all.assert_not_called()


def test_close_when_recording_ended_during_dialog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#15"""
    stub, _ = _make_close_stub(
        monkeypatch, mainwindow.QMessageBox.StandardButton.Yes)
    stub.multi_view_widget.is_recording_active.side_effect = [True, False]
    event = MagicMock()

    MainWindow.closeEvent(stub, event)

    event.ignore.assert_not_called()
    stub.multi_view_widget.request_recording_stop.assert_not_called()
    stub.multi_view_widget.stop_all.assert_called_once_with()


def test_main_window_stops_recording_then_exits(tmp_path: Path) -> None:
    """#16"""
    # Empty data directory: no registered camera, so no camera is opened
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        XDG_DATA_HOME=str(tmp_path),
    )

    result = subprocess.run(
        [sys.executable, "-c", CLOSE_WHILE_RECORDING_SCRIPT, str(SRC_DIR)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "stop_requested" in output, output
    assert "resume_selected" not in output, output
    assert "Traceback" not in output, output
    assert "Library.init was not called" not in output, output
