"""Tests for bug-016: closing the application without IC4 errors.

No real camera. The IC4 library is never initialized.
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

from mainwindow import MainWindow


SRC_DIR = Path(__file__).resolve().parent.parent / "src" / "synchroCap"

# Runs main.main() in a separate process. argv[1:] are prepended to sys.path.
CHILD_SCRIPT = """
import contextlib
import sys
import weakref

sys.path[:0] = sys.argv[1:]

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMainWindow

import main


@contextlib.contextmanager
def fake_init_context():
    yield
    print("library_exit", flush=True)


class FakeMainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.cycle = self
        finalizer = weakref.finalize(
            self, print, "window_released", flush=True)
        # Release at interpreter shutdown does not count
        finalizer.atexit = False
        QTimer.singleShot(0, self.close)


main.ic4.Library.init_context = fake_init_context
main.MainWindow = FakeMainWindow
main.main()
"""

# Runs main.main() with the real MainWindow and the real IC4 library.
# Only OpenGL rendering is removed. argv[1:] are prepended to sys.path.
REAL_WINDOW_SCRIPT = """
import sys

sys.path[:0] = sys.argv[1:]

import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer

display_window = imagingcontrol4.pyside6.display._DisplayWindow
display_window._lazy_initialize = lambda self: False
display_window._render_now = lambda self, force=False: None

import main


class ClosingMainWindow(main.MainWindow):

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(500, self.close)


main.MainWindow = ClosingMainWindow
main.main()
"""

# Same as REAL_WINDOW_SCRIPT, but runs gc.collect() three times before closing
# (feat-025). argv[1:] are prepended to sys.path.
GC_WINDOW_SCRIPT = """
import gc
import sys

sys.path[:0] = sys.argv[1:]

import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer

display_window = imagingcontrol4.pyside6.display._DisplayWindow
display_window._lazy_initialize = lambda self: False
display_window._render_now = lambda self, force=False: None

import main


class ClosingMainWindow(main.MainWindow):

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(500, self._collect_and_close)

    def _collect_and_close(self):
        for _ in range(3):
            gc.collect()
        self.close()


main.MainWindow = ClosingMainWindow
main.main()
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_stub_window() -> MagicMock:
    """Stand-in for the MainWindow instance in closeEvent."""
    stub = MagicMock()
    stub.grabber.is_streaming = False
    stub.grabber.is_device_valid = False
    stub.multi_view_widget.is_recording_active.return_value = False
    return stub


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_close_event_stops_all_previews() -> None:
    stub = _make_stub_window()

    MainWindow.closeEvent(stub, MagicMock())

    stub.multi_view_widget.stop_all.assert_called_once_with()
    stub.camera_settings_widget.stop_preview_only.assert_called_once_with()
    stub.calibration_widget.stop_live_view.assert_called_once_with()


def test_close_event_without_calibration_widget() -> None:
    stub = _make_stub_window()
    stub.calibration_widget = None

    MainWindow.closeEvent(stub, MagicMock())

    stub.multi_view_widget.stop_all.assert_called_once_with()
    stub.camera_settings_widget.stop_preview_only.assert_called_once_with()


def test_main_releases_window_before_library_exit(tmp_path: Path) -> None:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")

    result = subprocess.run(
        [sys.executable, "-c", CHILD_SCRIPT, str(SRC_DIR)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["window_released", "library_exit"]


def test_main_window_closes_without_errors(tmp_path: Path) -> None:
    # Empty data directory: no registered camera, so no camera is opened
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        XDG_DATA_HOME=str(tmp_path),
    )

    result = subprocess.run(
        [sys.executable, "-c", REAL_WINDOW_SCRIPT, str(SRC_DIR)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "Traceback" not in output, output
    assert "Error calling Python override" not in output, output
    assert "Library.init was not called" not in output, output


def test_main_window_closes_without_errors_after_gc(tmp_path: Path) -> None:
    # Same as the test above, but full garbage collections run before closing
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        XDG_DATA_HOME=str(tmp_path),
    )

    result = subprocess.run(
        [sys.executable, "-c", GC_WINDOW_SCRIPT, str(SRC_DIR)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "Traceback" not in output, output
    assert "Error calling Python override" not in output, output
    assert "Library.init was not called" not in output, output
