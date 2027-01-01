"""bug-016: 指定したタブで映像を出した後にウィンドウを閉じ、終わり方を確かめる（カメラの接続が必要）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行。1 回約 5 秒）:
    micromamba run -n SynchroCap python docs/issues/bug-016-ic4-errors-on-exit/experiments/close_repro.py TAB MODE
TAB : tab1（切り替えない）/ tab2 / tab3 / tab5 / device（Device メニューのカメラ）
MODE: none（src/ のコードのまま）/ stop（閉じるときに映像を止めるだけ）/ plan（止めて、部品も解放する）

- 画面は出さない（offscreen）。IC4 の表示用ウィンドウは offscreen で作れないため、普通の QWidget に置き換える
- アプリの設定ファイルは一時フォルダにコピーして使い、カメラへの保存値の適用は行わない
"""
import gc
import os
import shutil
import sys
import tempfile
from pathlib import Path

tab, mode = sys.argv[1], sys.argv[2]
assert tab in ("tab1", "tab2", "tab3", "tab5", "device") and mode in ("none", "stop", "plan")

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "synchroCap"))

import imagingcontrol4 as ic4
import imagingcontrol4.pyside6
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget


class _FakeDisplayWidget(QWidget):
    def as_display(self):
        if not hasattr(self, "_d"):
            self._d = ic4.ExternalOpenGLDisplay()
        return self._d


ic4.pyside6.DisplayWidget = _FakeDisplayWidget

import main as app_main
import ui_camera_settings

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        QTimer.singleShot(500, self._go)
        QTimer.singleShot(4000, self._report_and_close)

    def _go(self):
        entry = self.channel_registry.list_channels()[1]
        if tab == "tab2":
            self.tabs.setCurrentWidget(self.camera_settings_widget)
        elif tab == "tab3":
            self.tabs.setCurrentWidget(self.multi_view_widget)
            QTimer.singleShot(500, self._select)
        elif tab == "tab5":
            self.tabs.setCurrentWidget(self.calibration_widget)
            info = self.device_resolver.find_device_for_entry(entry)
            self.calibration_widget._start_live_view(info, entry.device_identity.serial)
        elif tab == "device":
            self.grabber.device_open(self.device_resolver.find_device_for_entry(entry))
            self.onDeviceOpened()

    def _select(self):
        # 接続されているカメラだけを、スロットに上から割り当てる
        found = [e for e in self.multi_view_widget._channel_entries
                 if self.device_resolver.find_device_for_entry(e) is not None]
        for slot, entry in zip(self.multi_view_widget.slots, found):
            slot["combo"].setCurrentIndex(slot["combo"].findData(entry))

    def _report_and_close(self):
        calib = self.calibration_widget._grabber
        print("STREAMING",
              "tab2:", int(self.camera_settings_widget.preview_grabber.is_streaming),
              "tab3:", sum(s["grabber"].is_streaming for s in self.multi_view_widget.slots),
              "tab5:", int(calib is not None and calib.is_streaming),
              "device:", int(self.grabber.is_streaming), flush=True)
        self.close()

    def closeEvent(self, ev):
        if mode != "none":
            self.multi_view_widget.stop_all()
            self.camera_settings_widget.stop_preview_only()
        super().closeEvent(ev)


def _main_plan():
    with ic4.Library.init_context():
        app = QApplication()
        app.setApplicationName("synchroCap")
        w = Driven()
        w.show()
        app.exec()
        del w
        gc.collect()


app_main.MainWindow = Driven
if mode == "plan":
    _main_plan()
else:
    app_main.main()
print("MAIN RETURNED", flush=True)
