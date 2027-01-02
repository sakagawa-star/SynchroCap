"""bug-018 直したアプリをそのまま動かし、8 台の録画の開始がそろうかを調べる（investigation.md 5.2）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-018-unsynchronized-recording-start/experiments/check_start_sync.py normal|delay|off 有効な回数 許す無効の回数

- normal: そのまま録画する
- delay:  5 台目の 1 回目の TIMESTAMP_LATCH の返事を 0.75 秒遅らせる
- off:    05520126 の PtpEnable を False にして Start を押す（録画が始まらなければ合格）。最後に必ず True に戻す
- 画面は出さない。設定ファイルは一時フォルダのコピーを使い、映像は一時フォルダに置いて最後に消す
"""
import gc
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

COND, RUNS, MAX_INVALID = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
if COND not in ("normal", "delay", "off"):
    raise SystemExit(f"unknown condition: {COND}")
START_AFTER, DURATION, LIMIT_NS = 5, 3, 1_000_000
FPS, MIN_ROWS, TARGET, RECOVER_S = 30, 90, "05520126", 120
DELAYED_LATCH = 21  # 1 台 5 回ずつ順に測るので、21 回目が 5 台目の 1 回目
HERE = Path(__file__).resolve().parent

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path[:0] = [str(HERE.parents[3] / "src" / "synchroCap")]
os.chdir(_data.name)

import imagingcontrol4 as ic4
import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

_dw = imagingcontrol4.pyside6.display._DisplayWindow
_dw._lazy_initialize = lambda self: False
_dw._render_now = lambda self, force=False: None

import main as app_main
import recording_controller
import ui_camera_settings

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None
errors = []
QMessageBox.critical = staticmethod(lambda *a, **k: (errors.append(a[2]), print("CRITICAL:", a[2], flush=True)))

results = []  # 1 回ごとの PASS / FAIL / INVALID
latch = {"count": 0, "delayed_ms": None}

if COND == "delay":
    _set_value = ic4.PropertyMap.set_value

    def _slow_set_value(self, prop, value):
        begin = time.monotonic()
        _set_value(self, prop, value)
        if prop == ic4.PropId.TIMESTAMP_LATCH:
            latch["count"] += 1
            if latch["count"] == DELAYED_LATCH:
                time.sleep(0.75)
                latch["delayed_ms"] = (time.monotonic() - begin) * 1000
                print(f"DELAYED latch #{DELAYED_LATCH} {latch['delayed_ms']:.1f} ms", flush=True)

    ic4.PropertyMap.set_value = _slow_set_value
if COND == "off":
    recording_controller.RecordingController._wait_all_slaves = lambda self, *a, **k: True


def finish(number: int, result: str, data: dict) -> None:
    save = HERE / "results" / f"{COND}-run{number}"
    save.mkdir(parents=True, exist_ok=True)
    (save / "result.json").write_text(json.dumps({"result": result, **data}, indent=1) + "\n")
    results.append(result)
    print(f"RUN {number} {result} {json.dumps(data)}", flush=True)


def judge(number: int, run: dict) -> None:
    """investigation.md 5.2 の合格の条件 1 で判定する"""
    save = HERE / "results" / f"{COND}-run{number}"
    save.mkdir(parents=True)
    stamps = {}
    for path in sorted(run["folder"].glob("cam*.csv")):
        shutil.copy(path, save)
        stamps[path.stem[3:]] = [int(x.split(",")[1]) for x in path.read_text().splitlines()[1:]]
    bad, spread, worst = [], None, None
    if any(abs(f - FPS) > 0.01 for f in run["fps"].values()):
        bad.append("fps")
    if COND == "delay" and latch["delayed_ms"] is None:
        bad.append("delay was not applied")
    empty = [s for s, t in stamps.items() if not t]
    if len(stamps) != 8:
        bad.append(f"csv files={len(stamps)}")
    elif not empty:
        firsts = [t[0] for t in stamps.values()]
        spread = max(firsts) - min(firsts)
        by_index = [{round((x - run["target"]) * FPS / 1e9 - 0.5): x for x in t} for t in stamps.values()]
        common = set.intersection(*(set(v) for v in by_index))
        worst = max((max(v[k] for v in by_index) - min(v[k] for v in by_index) for k in common), default=None)
        if spread > LIMIT_NS:
            bad.append("first spread")
        if worst is None or worst > LIMIT_NS:
            bad.append("frame spread")
    short = [s for s, t in stamps.items() if 0 < len(t) < MIN_ROWS]
    if short:
        bad.append(f"short {short}")
    finish(number, "FAIL" if bad else "INVALID" if empty else "PASS", {
        "problems": bad, "empty": empty, "rows": {s: len(t) for s, t in stamps.items()}, "fps": run["fps"],
        "target_ns": run["target"], "first_spread_ns": spread, "worst_spread_ns": worst,
        "delayed_ms": latch["delayed_ms"]})


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        self.run = None
        QTimer.singleShot(500, lambda: self.tabs.setCurrentWidget(self.multi_view_widget))
        QTimer.singleShot(1000, self._select)

    def _maps(self) -> dict:
        return {str(s["grabber"].device_info.serial): s["grabber"].device_property_map
                for s in self.multi_view_widget.slots if s["grabber"].is_device_valid}

    def _select(self):
        mv = self.multi_view_widget
        found = [e for e in mv._channel_entries if self.device_resolver.find_device_for_entry(e) is not None]
        for slot, entry in zip(mv.slots, found):
            slot["combo"].setCurrentIndex(slot["combo"].findData(entry))
        mv.rec_start_after_sec.setValue(START_AFTER)
        mv.rec_duration_sec.setValue(DURATION)
        mv.rec_format_mp4.setChecked(True)
        mv.recording_finished.connect(self._after_recording)
        QTimer.singleShot(1000, self._off if COND == "off" else self._record)

    def _record(self):
        mv = self.multi_view_widget
        latch.update(count=0, delayed_ms=None)
        mv.rec_start_button.click()
        rc = mv._recording_controller
        if not mv.is_recording_active():
            finish(len(results) + 1, "FAIL", {"problems": [f"not started: {rc.get_error_message()}"]})
            self.close()
            return
        self.run = {"folder": rc._output_dir, "target": rc._host_target_ns,
                    "fps": {s.serial: s.trigger_interval_fps for s in rc._slots}}

    def _after_recording(self):
        if COND != "off":
            QTimer.singleShot(500, self._check_and_next)

    def _check_and_next(self):
        judge(len(results) + 1, self.run)
        invalid = results.count("INVALID")
        if len(results) - invalid < RUNS and invalid <= MAX_INVALID:
            self._record()
        else:
            self.close()

    def _off(self):
        """05520126 の時計だけをずらして Start を押す。例外が出ても PtpEnable は必ず戻す"""
        mv, maps = self.multi_view_widget, self._maps()
        bad, recovered, states = [], None, {}
        try:
            if len(maps) != 8:
                bad.append(f"cameras={sorted(maps)}")
            else:
                maps[TARGET].set_value(ic4.PropId.PTP_ENABLE, False)
                time.sleep(2)
                mv.rec_start_button.click()
                if mv.is_recording_active():
                    bad.append("recording started")
                named = set(re.findall(r"\b\d{8}\b", " ".join(errors)))
                if named != {TARGET} or len(errors) != 1:
                    bad.append(f"error names {sorted(named)}, dialogs={len(errors)}")
        except Exception as e:
            bad.append(repr(e))
        finally:
            maps = self._maps()
            maps[TARGET].set_value(ic4.PropId.PTP_ENABLE, True)
            begin = time.monotonic()
            while time.monotonic() - begin < RECOVER_S:
                states = {s: m.get_value_str(ic4.PropId.PTP_STATUS) for s, m in maps.items()}
                if len(states) == 8 and set(states.values()) == {"Slave"}:
                    recovered = time.monotonic() - begin
                    break
                time.sleep(1)
        if recovered is None:
            bad.append("not all Slave")
        maps.clear()
        finish(1, "FAIL" if bad else "PASS", {"problems": bad, "errors": errors, "recovered_s": recovered, "states": states})
        self.close()

    def closeEvent(self, ev):
        for _ in range(3):
            gc.collect()
        super().closeEvent(ev)


app_main.MainWindow = Driven
app_main.main()

os.chdir("/")
print(f"DONE {COND} pass={results.count('PASS')} fail={results.count('FAIL')} invalid={results.count('INVALID')}", flush=True)
