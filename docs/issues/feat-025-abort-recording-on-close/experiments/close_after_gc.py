"""feat-025 イテレーション2: メモリ整理（gc）の後に閉じたときの表示部品のエラーを再現する（カメラ不要。約 3 秒）。

使い方（リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/feat-025-abort-recording-on-close/experiments/close_after_gc.py N MODE
N   : 閉じる前に gc.collect() を呼ぶ回数
MODE: none（src/ のコードのまま）/ delete（修正案。gc の前に shiboken6.delete(w) を呼ぶ。修正の実装前だけ使える）
最後に、片付いた後に呼ばれた表示部品の名前と回数を出す。空なら合格
"""
import collections
import gc
import inspect
import os
import sys
import tempfile
from pathlib import Path

count, mode = int(sys.argv[1]), sys.argv[2]
assert mode in ("none", "delete")
_data = tempfile.TemporaryDirectory()
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "synchroCap"))

import imagingcontrol4.pyside6.display as display
from PySide6.QtCore import QTimer

display._DisplayWindow._lazy_initialize = lambda self: False
display._DisplayWindow._render_now = lambda self, force=False: None

import main as app_main

names = {}
lost = collections.Counter()
_event_filter = display.DisplayWidget.eventFilter


def _checked_event_filter(self, obj, ev):
    if "_display_window" not in self.__dict__:
        lost[names.get(id(self), "?")] += 1
    return _event_filter(self, obj, ev)


display.DisplayWidget.eventFilter = _checked_event_filter


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        names[id(self.video_widget)] = "video_widget"
        names[id(self.camera_settings_widget.preview_widget)] = "tab2"
        for i, w in enumerate(self.multi_view_widget.findChildren(display.DisplayWidget), 1):
            names[id(w)] = f"tab3-{i}"
        QTimer.singleShot(500, self._go)

    def _go(self):
        for _ in range(count):
            gc.collect()
        QTimer.singleShot(200, self.close)


app_main.MainWindow = Driven
if mode == "delete":
    _src = inspect.getsource(app_main.main)
    _key = "        del w\n"
    assert _src.count(_key) == 1
    exec(_src.replace(_key, "        import shiboken6; shiboken6.delete(w)\n" + _key), app_main.__dict__)
app_main.main()
print("LOST:", dict(lost), flush=True)
