"""bug-017: アプリの画面の処理を通して、録画開始の失敗の後にもう一度開始できるかを確かめる（カメラの接続が必要）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行。約 15 秒）:
    micromamba run -n SynchroCap python docs/issues/bug-017-recording-blocked-after-failed-start/experiments/retry_repro.py MODE
MODE: none（src/ のコードのまま）/ plan（修正案。失敗の後に状態を IDLE に戻す）

- 1 回目の Start: PTP の状態を Master と偽り、0.5 秒で時間切れにする
- 2 回目の Start: PTP の状態は本物。PTP の待機を通った所で「STOP HERE」として失敗させる
  （カメラのトリガーなどの設定を変えず、録画もしない）
- 画面は出さない。設定ファイルは一時フォルダにコピーし、出力フォルダも一時フォルダに作る
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

mode = sys.argv[1]
assert mode in ("none", "plan")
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
from recording_controller import RecordingController, RecordingState

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None
QMessageBox.critical = staticmethod(lambda *a, **k: print("DIALOG:", a[2].replace("\n", " "), flush=True))

_real_status = RecordingController._get_ptp_status
_attempt = 0


def _status(self, grabber):
    return "Master" if _attempt == 1 else _real_status(self, grabber)


def _stop_here(self):
    self._set_error("STOP HERE (PTP wait passed)")
    return False


RecordingController._get_ptp_status = _status
RecordingController._calculate_and_schedule = _stop_here
RecordingController.PTP_SLAVE_TIMEOUT_S = 0.5
RecordingController.PTP_POLL_INTERVAL_S = 0.1

if mode == "plan":
    _real_prepare = RecordingController.prepare

    def _prepare(self, *args, **kwargs):
        was_idle = self._state == RecordingState.IDLE
        ok = _real_prepare(self, *args, **kwargs)
        if was_idle and not ok:
            self._state = RecordingState.IDLE
        return ok

    RecordingController.prepare = _prepare


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        QTimer.singleShot(500, self._go)

    def _go(self):
        mv = self.multi_view_widget
        self.tabs.setCurrentWidget(mv)
        QTimer.singleShot(500, self._select)

    def _select(self):
        mv = self.multi_view_widget
        found = [e for e in mv._channel_entries if self.device_resolver.find_device_for_entry(e) is not None]
        for slot, entry in zip(mv.slots, found):
            slot["combo"].setCurrentIndex(slot["combo"].findData(entry))
        QTimer.singleShot(500, self._start_twice)

    def _start_twice(self):
        global _attempt
        mv = self.multi_view_widget
        for _attempt in (1, 2):
            mv.rec_start_button.click()
            print(f"AFTER {_attempt}: state={mv._recording_controller.get_state().value}"
                  f" start_enabled={mv.rec_start_button.isEnabled()} label={mv.rec_status_label.text()}"
                  f" streaming={sum(s['grabber'].is_streaming for s in mv.slots)}", flush=True)
        self.close()


app_main.MainWindow = Driven
app_main.main()
