"""feat-028 直したアプリをそのまま動かし、8 台の突き合わせを調べる（design.md 9.3。feat-027 の check_result.py をもとにした）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/feat-028-frame-matching/experiments/check_matching.py 名前 秒数 回数 [drop|kill|pause|fps40]

- drop: 05520126 の 51・52・101 枚目と、41520554 の 121〜180 枚目（2 秒分）を、突き合わせの前に捨てる
- kill: 録画の開始の 3 秒後に、このスクリプトが起動した 05520126 の ffmpeg を止める
- pause: 録画の開始の 3 秒後に、同じ ffmpeg を 3 秒だけ一時停止する
- fps40: トリガー 40 fps、露光 2 ms。露光は全カメラを一時的に変え、最後に必ず元の値に戻して読み直す
- 位置の誤り: 埋めていない行の (撮影時刻 − 露光時間) が、開始時刻 + (行番号 − 1) × 間隔 + 2.17 ms から 1 ms 以上ずれた行
- 画面は出さない。設定は一時フォルダのコピーを使い、映像は一時フォルダに置いて最後に消す
- 結果は results/名前.json に書く
"""
import csv
import gc
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NAME, DURATION, RUNS = sys.argv[1], *map(int, sys.argv[2:4])
MODE = sys.argv[4] if len(sys.argv) > 4 else ""
assert MODE in ("", "drop", "kill", "pause", "fps40")
CAMERAS, START_AFTER, FPS, TARGET = 8, 2, 40 if MODE == "fps40" else 30, "05520126"
FRAMES, IV_NS = DURATION * FPS, round(1_000_000 / FPS) * 1000
DROP = {"05520126": {51, 52, 101}, "41520554": set(range(121, 181))} if MODE == "drop" else {}
HERE = Path(__file__).resolve().parent

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
if MODE == "fps40":
    _path = Path(_data.name) / "synchroCap" / "camera_settings.json"
    _settings = json.loads(_path.read_text())
    for _camera in _settings.values():
        _camera["trigger_interval_fps"] = 40.0
    _path.write_text(json.dumps(_settings))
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
dialogs = []
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL:", a[2], flush=True))
QMessageBox.warning = staticmethod(lambda *a, **k: (dialogs.append([a[1], a[2]]), print("WARNING:", a[1], a[2], flush=True)))

results = []
original_exposure = {}
done_ns = {}


class DroppingSink:
    """決めた番号の画像を、届かなかったことにする"""

    def __init__(self, sink, start_ns, delay_ns, numbers):
        self._sink, self._start_ns, self._delay_ns, self._numbers = sink, start_ns, delay_ns, numbers

    def __getattr__(self, name):
        return getattr(self._sink, name)

    def try_pop_output_buffer(self):
        while (buf := self._sink.try_pop_output_buffer()) is not None:
            number = round((buf.meta_data.device_timestamp_ns - self._delay_ns - self._start_ns) / IV_NS) + 1
            if number not in self._numbers:
                return buf
            buf.release()
        return None


_match = recording_controller.RecordingController._match_frames
_work = recording_controller.RecordingController._worker


def _match_with_drop(self):
    for s in self._slots:
        if s.serial in DROP:
            s.recording_sink = DroppingSink(s.recording_sink, self._host_target_ns, s.timestamp_delay_ns, DROP[s.serial])
    _match(self)


def _timed_worker(self, slot, *args):
    _work(self, slot, *args)
    done_ns[slot.serial] = time.time_ns()


recording_controller.RecordingController._match_frames = _match_with_drop
recording_controller.RecordingController._worker = _timed_worker


def video_frames(folder: Path, serial: str):
    """アプリの確認とは別の方法（全パケット）で枚数を数える"""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(folder / f"cam{serial}.mp4")],
                         capture_output=True, text=True).stdout.strip()
    return int(out) if out else None


def judge(run: dict) -> None:
    folder, slots, start = run["folder"], run["slots"], run["start_ns"]
    bad, cams = [], {}
    for s in slots:
        with open(folder / f"cam{s.serial}.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        filled = {int(r["frame_number"]) for r in rows if r["filled"] == "1"}
        # 1 ms には、README.md で測った遅れの端数とカメラの間の差が入る
        phase = [(int(r["device_timestamp_ns"]) - run["exposure_ns"][s.serial] - start - i * IV_NS - 2_170_000) / 1e6
                 for i, r in enumerate(rows) if r["filled"] == "0"]
        wrong = sum(abs(p) >= 1 for p in phase)
        cams[s.serial] = {"rows": len(rows), "frames": s.frame_count, "video": video_frames(folder, s.serial),
                          "filled": len(filled), "wrong": wrong,
                          "phase_ms": [round(min(phase), 4), round(max(phase), 4)] if phase else None}
        broken = MODE == "kill" and s.serial == TARGET
        if [int(r["frame_number"]) for r in rows] != list(range(1, len(rows) + 1)) or wrong:
            bad.append(f"{s.serial} position")
        if not broken and not len(rows) == s.frame_count == cams[s.serial]["video"] == FRAMES:
            bad.append(f"{s.serial} counts")
        if filled != DROP.get(s.serial, set()):
            bad.append(f"{s.serial} filled={len(filled)}")
    problems = run["problems"]
    named = {p.split(":")[0] for p in problems}
    expected = {TARGET} if MODE == "kill" else set(DROP)
    if len(slots) != CAMERAS:
        bad.append(f"cameras={len(slots)}")
    if named != expected or len(dialogs) != bool(expected):
        bad.append(f"named={sorted(named)} dialogs={len(dialogs)}")
    last_write_s = (max(done_ns.values()) - start - (FRAMES - 1) * IV_NS) / 1e9
    if MODE == "" and last_write_s > 2:
        bad.append("end time")
    results.append({"result": "FAIL" if bad else "PASS", "bad": bad, "problems": problems, "dialogs": list(dialogs),
                    "last_write_after_last_instant_s": round(last_write_s, 3), "cameras": cams})
    print(f"RUN {len(results)}", json.dumps(results[-1], ensure_ascii=False), flush=True)


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        self.run = None
        QTimer.singleShot(500, lambda: self.tabs.setCurrentWidget(self.multi_view_widget))
        QTimer.singleShot(1000, self._select)

    def _select(self):
        mv = self.multi_view_widget
        found = [e for e in mv._channel_entries if self.device_resolver.find_device_for_entry(e) is not None]
        for slot, entry in zip(mv.slots, found[:CAMERAS]):
            slot["combo"].setCurrentIndex(slot["combo"].findData(entry))
        mv.rec_start_after_sec.setValue(START_AFTER)
        mv.rec_duration_sec.setValue(DURATION)
        mv.rec_format_mp4.setChecked(True)
        mv.recording_finished.connect(self._after_recording)
        QTimer.singleShot(1000, self._record)

    def _record(self):
        mv = self.multi_view_widget
        dialogs.clear()
        done_ns.clear()
        if MODE == "fps40":
            for slot in mv.slots:
                pm = slot["grabber"].device_property_map
                serial = slot["grabber"].device_info.serial
                original_exposure.setdefault(serial, pm.get_value_float(ic4.PropId.EXPOSURE_TIME))
                pm.set_value(ic4.PropId.EXPOSURE_TIME, 2000.0)
            print("exposure before:", original_exposure, flush=True)
        mv.rec_start_button.click()
        rc = mv._recording_controller
        if not mv.is_recording_active():
            results.append({"result": "FAIL", "bad": [f"not started: {rc.get_error_message()}"]})
            print(results[-1], flush=True)
            self.close()
            return
        self.run = {"folder": Path(_data.name) / rc._output_dir, "slots": list(rc._slots), "start_ns": rc._host_target_ns,
                    "exposure_ns": {s.serial: s.timestamp_delay_ns - rc.TIMESTAMP_DELAY_NS for s in rc._slots}}
        if MODE == "kill":
            QTimer.singleShot((START_AFTER + 3) * 1000, lambda: self._signal(signal.SIGKILL))
        if MODE == "pause":
            QTimer.singleShot((START_AFTER + 3) * 1000, lambda: self._signal(signal.SIGSTOP))
            QTimer.singleShot((START_AFTER + 6) * 1000, lambda: self._signal(signal.SIGCONT))

    def _signal(self, number):
        for s in self.run["slots"]:
            if s.serial == TARGET:
                print(number.name, "ffmpeg", s.serial, flush=True)
                s.ffmpeg_proc.send_signal(number)

    def _after_recording(self):
        QTimer.singleShot(500, self._check_and_next)

    def _check_and_next(self):
        self.run["problems"] = self.multi_view_widget._recording_controller.get_problems()
        judge(self.run)
        self.run = None
        if len(results) < RUNS:
            self._record()
        else:
            self.close()

    def closeEvent(self, ev):
        for _ in range(3):
            gc.collect()
        super().closeEvent(ev)


app_main.MainWindow = Driven


def restore_exposure():
    with ic4.Library.init_context():
        for d in ic4.DeviceEnum.devices():
            if d.serial in original_exposure:
                g = ic4.Grabber()
                g.device_open(d)
                pm = g.device_property_map
                pm.set_value(ic4.PropId.EXPOSURE_TIME, original_exposure[d.serial])
                print(f"restored {d.serial} {original_exposure[d.serial]} -> {pm.get_value_float(ic4.PropId.EXPOSURE_TIME)}", flush=True)
                g.device_close()
                pm = g = None
        d = None
        gc.collect()


try:
    app_main.main()
finally:
    if original_exposure:
        restore_exposure()

os.chdir("/")
(HERE / "results").mkdir(exist_ok=True)
(HERE / "results" / f"{NAME}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n")
passed = sum(r["result"] == "PASS" for r in results)
print(f"DONE {NAME} pass={passed}/{RUNS}", flush=True)
