"""feat-027 直したアプリをそのまま動かし、録画の結果の確認を調べる（design.md 9.2）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/feat-027-recording-result-check/experiments/check_result.py 名前 mp4|raw 台数 秒数 回数 [kill]

- kill: 録画の開始の 3 秒後に、このスクリプトが起動した 05520126 の ffmpeg を止める
- 画面は出さない。設定は一時フォルダのコピーを使い、映像は一時フォルダに置いて最後に消す
- 結果は results/名前.json に書く
"""
import gc
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NAME, FMT, CAMERAS, DURATION, RUNS = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:6])
KILL = sys.argv[6:] == ["kill"]
START_AFTER, FPS, TARGET = 2, 30, "05520126"
HERE = Path(__file__).resolve().parent

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path[:0] = [str(HERE.parents[3] / "src" / "synchroCap")]
os.chdir(_data.name)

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

check_s = [0.0]
_check_mp4 = recording_controller.RecordingController._check_mp4


def _timed_check(self, *args):
    begin = time.monotonic()
    _check_mp4(self, *args)
    check_s[0] += time.monotonic() - begin


recording_controller.RecordingController._check_mp4 = _timed_check
results = []


def video_frames(folder: Path, serial: str):
    """アプリの確認とは別の方法で枚数を数える。MP4 は全パケット、Raw は全ヘッダを読む"""
    if FMT == "mp4":
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                              "stream=nb_read_packets", "-of", "csv=p=0", str(folder / f"cam{serial}.mp4")],
                             capture_output=True, text=True).stdout.strip()
        return int(out) if out else None
    count = 0
    for path in sorted(folder.glob(f"cam{serial}_*.raw")):
        with open(path, "rb") as f:
            f.seek(40)
            while head := f.read(24):
                count += 1
                f.seek(struct.unpack("<4sIQq", head)[1], 1)
    return count


def judge(run: dict) -> None:
    folder, slots = run["folder"], run["slots"]
    bad, cams = [], {}
    for s in slots:
        rows = len((folder / f"cam{s.serial}.csv").read_text().splitlines()) - 1
        cams[s.serial] = {"rows": rows, "frames": s.frame_count, "video": video_frames(folder, s.serial)}
        broken = KILL and s.serial == TARGET
        if not broken and not (rows == s.frame_count == cams[s.serial]["video"] >= DURATION * FPS):
            bad.append(f"{s.serial} counts")
    problems = run["problems"]
    named = [p.split(":")[0] for p in problems]
    if len(slots) != CAMERAS:
        bad.append(f"cameras={len(slots)}")
    if named != ([TARGET] if KILL else []) or len(dialogs) != len(named[:1]):
        bad.append(f"named={named} dialogs={len(dialogs)}")
    if check_s[0] > 5:
        bad.append("check time")
    results.append({"result": "FAIL" if bad else "PASS", "bad": bad, "problems": problems, "dialogs": list(dialogs),
                    "check_mp4_s": round(check_s[0], 3), "cameras": cams})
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
        (mv.rec_format_mp4 if FMT == "mp4" else mv.rec_format_raw).setChecked(True)
        mv.recording_finished.connect(self._after_recording)
        QTimer.singleShot(1000, self._record)

    def _record(self):
        mv = self.multi_view_widget
        dialogs.clear()
        check_s[0] = 0.0
        mv.rec_start_button.click()
        rc = mv._recording_controller
        if not mv.is_recording_active():
            results.append({"result": "FAIL", "bad": [f"not started: {rc.get_error_message()}"]})
            print(results[-1], flush=True)
            self.close()
            return
        self.run = {"folder": Path(_data.name) / rc._output_dir, "slots": list(rc._slots)}
        if KILL:
            QTimer.singleShot((START_AFTER + 3) * 1000, self._kill)

    def _kill(self):
        for s in self.run["slots"]:
            if s.serial == TARGET:
                print("KILL ffmpeg", s.serial, flush=True)
                s.ffmpeg_proc.kill()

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
app_main.main()

os.chdir("/")
(HERE / "results").mkdir(exist_ok=True)
(HERE / "results" / f"{NAME}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n")
passed = sum(r["result"] == "PASS" for r in results)
print(f"DONE {NAME} pass={passed}/{RUNS}", flush=True)
