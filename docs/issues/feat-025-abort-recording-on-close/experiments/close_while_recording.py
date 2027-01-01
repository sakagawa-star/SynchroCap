"""feat-025: 録画中にウィンドウを閉じ、保存されたファイルと終わり方を確かめる（実装後に使う。カメラの接続が必要）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/feat-025-abort-recording-on-close/experiments/close_while_recording.py FORMAT WHEN
FORMAT: mp4 / raw
WHEN  : mid（録画の途中で Yes）/ wait（開始待ちの間に Yes）/ cancel（録画中に No。終わった後に閉じる）

- 8 台を実際に録画する。カメラのトリガーの設定は、通常の録画と同じように変わる
- 閉じる前に gc.collect() を 3 回呼ぶ（feat-025 イテレーション2）
- 画面は出さない。設定ファイルは一時フォルダにコピーし、出力も一時フォルダに置いて最後に消す
- 最後に「RESULT: PASS」または「RESULT: FAIL 理由」を出す（終了コードと Traceback は呼び出し側で確かめる）
"""
import gc
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

fmt, when = sys.argv[1], sys.argv[2]
assert fmt in ("mp4", "raw") and when in ("mid", "wait", "cancel")
START_AFTER, DURATION, CLOSE_AT = {"mid": (2, 20, 5.0), "wait": (30, 20, 2.0), "cancel": (2, 5, 4.0)}[when]
FPS = 30

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "synchroCap"))
os.chdir(_data.name)

import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

_dw = imagingcontrol4.pyside6.display._DisplayWindow
_dw._lazy_initialize = lambda self: False
_dw._render_now = lambda self, force=False: None

import main as app_main
import ui_camera_settings

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None
t_yes = None
dialogs = 0


def _question(*args, **kwargs):
    global t_yes, dialogs
    dialogs += 1
    print("DIALOG:", args[2].replace("\n", " "), flush=True)
    if when == "cancel":
        return QMessageBox.StandardButton.No
    t_yes = time.monotonic()
    return QMessageBox.StandardButton.Yes


QMessageBox.question = staticmethod(_question)
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL:", a[2], flush=True))


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        QTimer.singleShot(500, lambda: self.tabs.setCurrentWidget(self.multi_view_widget))
        QTimer.singleShot(1000, self._select)

    def _select(self):
        mv = self.multi_view_widget
        found = [e for e in mv._channel_entries if self.device_resolver.find_device_for_entry(e) is not None]
        for slot, entry in zip(mv.slots, found):
            slot["combo"].setCurrentIndex(slot["combo"].findData(entry))
        mv.rec_start_after_sec.setValue(START_AFTER)
        mv.rec_duration_sec.setValue(DURATION)
        (mv.rec_format_mp4 if fmt == "mp4" else mv.rec_format_raw).setChecked(True)
        QTimer.singleShot(500, self._record)

    def _record(self):
        mv = self.multi_view_widget
        mv.rec_start_button.click()
        print("ACTIVE:", mv.is_recording_active(), flush=True)
        if when == "cancel":
            # ウィンドウを掴む関数をつなぐと、終了時に部品が解放されない。メソッドをつなぐ
            mv.recording_finished.connect(self._close_later)
        QTimer.singleShot(int(CLOSE_AT * 1000), self._close_twice)

    def _close_later(self):
        QTimer.singleShot(1000, self.close)

    def _close_twice(self):
        self.close()
        if when != "cancel":
            self.close()  # 後始末の間の 2 回目。ダイアログが増えないこと

    def closeEvent(self, ev):
        for _ in range(3):
            gc.collect()
        super().closeEvent(ev)


app_main.MainWindow = Driven
app_main.main()
t_end = time.monotonic()


def _raw_frames(serial: str, folder: Path) -> int:
    """Raw を最後まで読み、フレーム数を返す。途中で欠けていれば例外にする"""
    count = 0
    for path in sorted(folder.glob(f"cam{serial}_*.raw")):
        size = path.stat().st_size
        with path.open("rb") as f:
            assert f.read(4) == b"SRAW", path
            pos = 40
            while pos < size:
                f.seek(pos)
                magic, payload, index, _ts = struct.unpack("<4sIQq", f.read(24))
                assert magic == b"FRAM" and index == count, (path, pos)
                pos += 24 + payload
                count += 1
            assert pos == size, f"{path}: truncated"
    return count


def _mp4_frames(serial: str, folder: Path) -> int:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(folder / f"cam{serial}.mp4")],
        capture_output=True, text=True)
    if r.returncode or r.stderr:
        raise AssertionError(f"ffprobe {serial}: {r.stderr.strip()}")
    return int(r.stdout.strip() or 0)


problems = []
folder = next(Path("captures").iterdir())
csvs = sorted(folder.glob("*.csv"))
if len(csvs) != 8:
    problems.append(f"csv files={len(csvs)}")
if dialogs != 1:
    problems.append(f"dialogs={dialogs}")
for path in csvs:
    serial = path.stem[3:]
    rows = len(path.read_text().splitlines()) - 1
    if when == "wait":
        frames = rows
    else:
        frames = (_mp4_frames if fmt == "mp4" else _raw_frames)(serial, folder)
    print(f"FILE: {serial} video={frames} csv={rows}", flush=True)
    low, high = {"mid": (1, DURATION * FPS - 1), "wait": (0, 0), "cancel": (DURATION * FPS, 10**9)}[when]
    if frames != rows or not low <= rows <= high:
        problems.append(f"{serial} video={frames} csv={rows}")
if t_yes is not None:
    print(f"YES TO EXIT: {t_end - t_yes:.2f}s", flush=True)
    if t_end - t_yes > 10:
        problems.append("slow exit")
os.chdir("/")
print("RESULT:", "FAIL " + "; ".join(problems) if problems else "PASS", flush=True)
