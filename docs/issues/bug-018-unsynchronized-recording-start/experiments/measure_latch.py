"""bug-018: カメラの時計を読む命令（TIMESTAMP_LATCH）の往復時間と、時計の差を測る（測定。合否の判定はしない）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-018-unsynchronized-recording-start/experiments/measure_latch.py [秒数]

- アプリを画面なしで起動し、Tab3 に 8 台のプレビューを出した状態（録画の準備のときと同じ）で測る
- 録画はしない。カメラの設定は変えない。設定ファイルは一時フォルダのコピーを使う
"""
import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 40
_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "synchroCap"))
os.chdir(_data.name)

import imagingcontrol4 as ic4
import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer

_dw = imagingcontrol4.pyside6.display._DisplayWindow
_dw._lazy_initialize = lambda self: False
_dw._render_now = lambda self, force=False: None

import main as app_main
import ui_camera_settings

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None
rounds = []  # [{serial: (before, after, camera)}]


def pct(v, p):
    return sorted(v)[min(len(v) - 1, int(len(v) * p))]


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        QTimer.singleShot(500, self._tab)
        QTimer.singleShot(1000, self._select)

    def _tab(self):
        self.tabs.setCurrentWidget(self.multi_view_widget)

    def _select(self):
        mv = self.multi_view_widget
        found = [e for e in mv._channel_entries if self.device_resolver.find_device_for_entry(e) is not None]
        for slot, entry in zip(mv.slots, found):
            slot["combo"].setCurrentIndex(slot["combo"].findData(entry))
        QTimer.singleShot(3000, self._measure)

    def _measure(self):
        maps = []
        for slot in self.multi_view_widget.slots:
            g = slot["grabber"]
            if g.is_device_valid:
                maps.append((g.device_info.serial, g.device_property_map))
        print("cameras:", len(maps), flush=True)
        end = time.monotonic() + SECONDS
        while time.monotonic() < end:
            r = {}
            for serial, pm in maps:
                b = time.time_ns()
                pm.set_value(ic4.PropId.TIMESTAMP_LATCH, True)
                a = time.time_ns()
                r[serial] = [b, a]
            for serial, pm in maps:
                t = time.time_ns()
                r[serial].append(int(pm.get_value_float(ic4.PropId.TIMESTAMP_LATCH_VALUE)))
                r[serial].append(time.time_ns() - t)
            rounds.append(r)
            time.sleep(0.02)
        maps.clear()
        self.close()


app_main.MainWindow = Driven
app_main.main()

serials = list(rounds[0])
print("rounds:", len(rounds))
print("## 命令 1 回の往復時間 [ms] と、往復の真ん中を基準にした時計の差 [ms]")
for s in serials:
    rtt = [(r[s][1] - r[s][0]) / 1e6 for r in rounds]
    mid = [(r[s][2] - (r[s][0] + r[s][1]) / 2) / 1e6 for r in rounds]
    best = min(rounds, key=lambda r: r[s][1] - r[s][0])[s]
    print(f"{s}: rtt min={min(rtt):.3f} p50={statistics.median(rtt):.3f} p99={pct(rtt, .99):.3f} max={max(rtt):.3f}"
          f" | diff p50={statistics.median(mid):+.3f} min={min(mid):+.3f} max={max(mid):+.3f}"
          f" | 最短の往復のとき diff={(best[2] - (best[0] + best[1]) / 2) / 1e6:+.3f} rtt={(best[1] - best[0]) / 1e6:.3f}")
print("## 1 巡ごと: 今の計算方法での、8 台の差の幅 [ms]")
spread = []
for r in rounds:
    ref = (r[serials[0]][0] + r[serials[-1]][1]) // 2
    d = [(r[s][2] - ref) / 1e6 for s in serials]
    spread.append(max(d) - min(d))
print(f"min={min(spread):.3f} p50={statistics.median(spread):.3f} p99={pct(spread, .99):.3f} max={max(spread):.3f}  50ms超={sum(x > 50 for x in spread)} 回")
print("## 1 巡ごと: 8 台に共通の時計の差がとりうる範囲 [カメラ-after, カメラ-before] の重なり [ms]")
lo = [max((r[s][2] - r[s][1]) / 1e6 for s in serials) for r in rounds]
hi = [min((r[s][2] - r[s][0]) / 1e6 for s in serials) for r in rounds]
w = [h - l for l, h in zip(lo, hi)]
print(f"幅 min={min(w):.4f} p50={statistics.median(w):.4f} max={max(w):.4f}  重ならない回={sum(x < 0 for x in w)}")
print(f"真ん中 min={min((l + h) / 2 for l, h in zip(lo, hi)):+.4f} max={max((l + h) / 2 for l, h in zip(lo, hi)):+.4f}")
print("## 20 ms を超えた命令（回, カメラ, 往復 ms, カメラの時刻-before ms, after-カメラの時刻 ms）")
for i, r in enumerate(rounds):
    for s in serials:
        b, a, c, read = r[s]
        if a - b > 20e6 or read > 20e6:
            print(i, s, f"latch={(a - b) / 1e6:.1f} 前={(c - b) / 1e6:.1f} 後={(a - c) / 1e6:.1f} 読み取り={read / 1e6:.1f}")
