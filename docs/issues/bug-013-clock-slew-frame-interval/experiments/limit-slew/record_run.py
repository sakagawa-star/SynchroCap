"""bug-013 の試験用の録画。アプリをそのまま動かし、8 台を MP4 で 2100 秒録画して CSV だけを残す。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-013-clock-slew-frame-interval/experiments/limit-slew/record_run.py [秒数 保存先]

画面は出さない。設定は一時フォルダのコピーを使い、映像は一時フォルダに置いて最後に消す。
録画の開始時刻になったら、保存先に recording.started を作る。
録画が終わって CSV を写した後、開始時刻と秒数を recording.json に書く（録画が途中で終わると作られない）。
"""
import gc
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DURATION = int(sys.argv[1]) if len(sys.argv) > 1 else 2100
SAVE = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else HERE / "results"
SAVE.mkdir(parents=True, exist_ok=True)
_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path[:0] = [str(HERE.parents[4] / "src" / "synchroCap")]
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
        mv.rec_start_after_sec.setValue(5)
        mv.rec_duration_sec.setValue(DURATION)
        mv.rec_format_mp4.setChecked(True)
        mv.recording_finished.connect(lambda *a: QTimer.singleShot(500, self._save))
        QTimer.singleShot(1000, self._record)

    def _record(self):
        mv = self.multi_view_widget
        mv.rec_start_button.click()
        rc = mv._recording_controller
        if not mv.is_recording_active():
            print("NOT STARTED", rc.get_error_message(), flush=True)
            self.close()
            return
        self.folder, self.start_ns = rc._output_dir, rc._host_target_ns
        wait_ms = max(0, int(rc._host_target_ns / 1e6 - time.time() * 1000)) + 1000
        QTimer.singleShot(wait_ms, lambda: ((SAVE / "recording.started").touch(), print("RECORDING", flush=True)))

    def _save(self):
        for path in sorted(self.folder.glob("cam*.csv")):
            shutil.copy(path, SAVE)
            print(path.name, len(path.read_text().splitlines()) - 1, flush=True)
        (SAVE / "recording.json").write_text(json.dumps({"start_ns": self.start_ns, "duration_s": DURATION}) + "\n")
        self.close()

    def closeEvent(self, ev):
        for _ in range(3):
            gc.collect()
        super().closeEvent(ev)


app_main.MainWindow = Driven
app_main.main()
os.chdir("/")
print("DONE", flush=True)
