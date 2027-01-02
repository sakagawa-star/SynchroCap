"""bug-018 実験A: 8 台に同じ開始時刻を渡して録画し、フレームの時刻の差を調べる（criteria.md 4 章）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-018-unsynchronized-recording-start/experiments/common-start/run_a.py LABEL 有効な回数 許す無効の回数

- アプリのコードは変えず、開始時刻の決め方だけをこのスクリプトの中で差し替える
- 画面は出さない。設定ファイルは一時フォルダのコピーを使い、映像は一時フォルダに置いて最後に消す
"""
import gc
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

LABEL, RUNS, MAX_INVALID = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
START_AFTER, DURATION, LIMIT_NS = 5, 3, 1_000_000
FPS, FRAME_NS, MIN_ROWS = 30, 33_300_000, 90
HERE = Path(__file__).resolve().parent

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path[:0] = [str(HERE), str(HERE.parents[4] / "src" / "synchroCap")]
os.chdir(_data.name)

import imagingcontrol4 as ic4
import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

_dw = imagingcontrol4.pyside6.display._DisplayWindow
_dw._lazy_initialize = lambda self: False
_dw._render_now = lambda self, force=False: None

import clock_check
import main as app_main
import recording_controller
import ui_camera_settings

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL:", a[2], flush=True))

results = []  # 1 回ごとの PASS / FAIL / INVALID
runs = []  # 1 回ごとの {target, folder, fps, before, after}


def judge(i: int, run: dict) -> str:
    """1 回の録画を criteria.md 4 章で判定し、CSV と結果を results/ に残す。PASS / FAIL / INVALID を返す"""
    bad = []
    for when in ("before", "after"):
        ok = [s for s, r in run[when].items() if r[2] == "OK"]
        if len(ok) != 8:
            bad.append(f"A1 {when} ok={len(ok)}")
    stamps = {}
    save = HERE / "results" / f"{LABEL}-run{i}"
    save.mkdir(parents=True)
    for path in sorted(run["folder"].glob("cam*.csv")):
        shutil.copy(path, save)
        stamps[path.stem[3:]] = [int(x.split(",")[1]) for x in path.read_text().splitlines()[1:]]
    for serial, t in sorted(stamps.items()):
        first = f"{(t[0] - run['target']) / 1e6:+.4f}" if t else "none"
        print(f"CSV run{i} {serial} rows={len(t)} first_minus_target_ms={first}", flush=True)
    spread = worst = None
    common = set()
    empty = [s for s, t in stamps.items() if not t]
    if len(stamps) != 8:
        bad.append(f"csv files={len(stamps)}")
    elif not empty:
        firsts = [t[0] for t in stamps.values()]
        spread = max(firsts) - min(firsts)
        if spread > LIMIT_NS:
            bad.append("A2")
        if any(not 0 <= t - run["target"] < FRAME_NS for t in firsts):
            bad.append("A3")
        # 何番目のトリガーのフレームかを時刻から求め、8 台にそろっている番号だけを比べる
        by_index = {s: {round((x - run["target"]) * FPS / 1e9 - 0.5): x for x in t} for s, t in stamps.items()}
        common = set.intersection(*(set(v) for v in by_index.values()))
        worst = max((max(v[k] for v in by_index.values()) - min(v[k] for v in by_index.values()) for k in common), default=None)
        if worst is None or worst > LIMIT_NS:
            bad.append("A4")
        short = [s for s, t in stamps.items() if len(t) < MIN_ROWS]
        if short:
            bad.append(f"A5 {short}")
    result = "FAIL" if bad else "INVALID" if empty else "PASS"
    (save / "result.json").write_text(json.dumps({
        "result": result, "problems": bad, "empty": empty, "target_ns": run["target"], "fps": run["fps"],
        "exposure": run["exposure"], "before": run["before"], "after": run["after"],
        "first_spread_ns": spread, "worst_spread_ns": worst, "common_triggers": len(common)}, indent=1) + "\n")
    print(f"RUN {i} {result} {'; '.join(bad)} empty={empty} first_spread_ms={None if spread is None else spread / 1e6} "
          f"worst_spread_ms={None if worst is None else worst / 1e6} common={len(common)}", flush=True)
    return result


def save_not_started(reason: str) -> None:
    """録画が始まらなかった回を不合格として残す。CSV は見出しだけなので残さない"""
    number = len(results) + 1
    got = runs[number - 1] if len(runs) >= number else {}  # _common_start に着く前の失敗では、値がない
    save = HERE / "results" / f"{LABEL}-run{number}"
    save.mkdir(parents=True)
    (save / "result.json").write_text(json.dumps(
        {"result": "FAIL", "problems": [f"not started: {reason}"],
         **{k: v for k, v in got.items() if k != "folder"}}, indent=1) + "\n")
    results.append("FAIL")
    print(f"RUN {number} FAIL not started: {reason}", flush=True)


def _common_start(self) -> bool:
    """RecordingController._calculate_and_schedule の代わり。時計を調べ、全台に同じ開始時刻を渡す"""
    run = {"folder": self._output_dir, "fps": {}, "exposure": {}, "before": {}, "after": {}, "target": 0}
    runs.append(run)
    maps = {}
    for slot in self._slots:
        pm = slot.grabber.device_property_map
        slot.width = pm.get_value_int(ic4.PropId.WIDTH)
        slot.height = pm.get_value_int(ic4.PropId.HEIGHT)
        slot.fps = pm.get_value_float(ic4.PropId.ACQUISITION_FRAME_RATE)
        run["fps"][slot.serial] = slot.trigger_interval_fps
        maps[slot.serial] = pm
        run["exposure"][slot.serial] = (pm.get_value_str(ic4.PropId.EXPOSURE_AUTO), pm.get_value_float(ic4.PropId.EXPOSURE_TIME))
    wrong = {s: f for s, f in run["fps"].items() if abs(f - FPS) > 0.01}
    if wrong:
        self._set_error(f"Trigger fps is not {FPS}: {wrong}")
        return False
    run["before"] = clock_check.check_all(maps)
    clock_check.show(f"run{len(runs)}-before", run["before"])
    bad = [s for s, r in run["before"].items() if r[2] != "OK"]
    if bad:
        self._set_error(f"Clock check failed: {bad}")
        return False
    self._host_target_ns = time.time_ns() + int(self._start_delay_s * 1_000_000_000)
    self._start_monotonic = time.monotonic() + self._start_delay_s
    run["target"] = self._host_target_ns
    for slot in self._slots:
        slot.delta_ns = 0
        if not self._configure_action_scheduler(slot):
            return False
    return True


recording_controller.RecordingController._calculate_and_schedule = _common_start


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
        mv.rec_format_mp4.setChecked(True)
        # ウィンドウを掴む関数をつなぐと、終了時に部品が解放されない。メソッドをつなぐ
        mv.recording_finished.connect(self._after_recording)
        QTimer.singleShot(1000, self._record)

    def _record(self):
        mv = self.multi_view_widget
        mv.rec_start_button.click()
        if not mv.is_recording_active():
            save_not_started(mv._recording_controller.get_error_message())
            self.close()

    def _after_recording(self):
        QTimer.singleShot(500, self._check_and_next)

    def _check_and_next(self):
        maps = {str(s["grabber"].device_info.serial): s["grabber"].device_property_map
                for s in self.multi_view_widget.slots if s["grabber"].is_device_valid}
        runs[-1]["after"] = clock_check.check_all(maps)
        clock_check.show(f"run{len(runs)}-after", runs[-1]["after"])
        maps.clear()
        results.append(judge(len(runs), runs[-1]))
        invalid = results.count("INVALID")
        if len(results) - invalid < RUNS and invalid <= MAX_INVALID:
            self._record()
        else:
            self.close()

    def closeEvent(self, ev):
        for _ in range(3):
            gc.collect()
        super().closeEvent(ev)


app_main.MainWindow = Driven
app_main.main()

os.chdir("/")
print(f"DONE {LABEL} pass={results.count('PASS')} fail={results.count('FAIL')} invalid={results.count('INVALID')}", flush=True)
