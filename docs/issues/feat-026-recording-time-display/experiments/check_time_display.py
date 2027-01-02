"""feat-026: 録画して、Status 欄の秒数の表示を確かめる（実装後に使う。カメラの接続が必要）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/feat-026-recording-time-display/experiments/check_time_display.py FORMAT WHEN
FORMAT: mp4 / raw
WHEN  : normal（最後まで録画し、終わって 1 秒後に閉じる）/ abort（Start の 8 秒後に閉じ、3 秒後に Yes）

- 8 台を実際に録画する。カメラのトリガーの設定は、通常の録画と同じように変わる
- 画面は出さない。設定ファイルは一時フォルダにコピーし、出力も一時フォルダに置いて最後に消す
- 最後に「RESULT: PASS」または「RESULT: FAIL 理由」を出す（design.md 9.2 の合格条件 1〜5。
  条件 6 の終了コード・Traceback などは呼び出し側で確かめる）
"""
import gc
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

fmt, when = sys.argv[1], sys.argv[2]
assert fmt in ("mp4", "raw") and when in ("normal", "abort")
START_AFTER, DURATION, CLOSE_AT, DIALOG_OPEN = 5, 10, 8.0, 3.0

_data = tempfile.TemporaryDirectory()
shutil.copytree(Path.home() / ".local/share/synchroCap", Path(_data.name) / "synchroCap")
os.environ["XDG_DATA_HOME"] = _data.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "synchroCap"))
os.chdir(_data.name)

import imagingcontrol4.pyside6.display
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

_dw = imagingcontrol4.pyside6.display._DisplayWindow
_dw._lazy_initialize = lambda self: False
_dw._render_now = lambda self, force=False: None

import main as app_main
import ui_camera_settings

ui_camera_settings.CameraSettingsWidget._apply_persisted_settings = lambda self, pm: None
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL:", a[2], flush=True))

history = []  # (Status 欄の文字, 読んだ時刻 ns)
trigger_fps = {}  # serial -> トリガーの fps
dialog_texts = []  # [ダイアログを出す直前の文字, Yes を押す直前の文字]
dialogs = 0


class Driven(app_main.MainWindow):
    def __init__(self):
        super().__init__()
        self._poll = QTimer(self)
        self._poll.setInterval(50)
        self._poll.timeout.connect(self._read_status)
        QTimer.singleShot(500, lambda: self.tabs.setCurrentWidget(self.multi_view_widget))
        QTimer.singleShot(1000, self._select)

    def _read_status(self):
        text = self.multi_view_widget.rec_status_label.text()
        if not history or history[-1][0] != text:
            now_ns = time.time_ns()
            history.append((text, now_ns))
            print(f"STATUS: {now_ns} {text}", flush=True)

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
        self._read_status()
        self._poll.start()
        if when == "normal":
            # ウィンドウを掴む関数をつなぐと、終了時に部品が解放されない。メソッドをつなぐ
            mv.recording_finished.connect(self._close_later)
        mv.rec_start_button.click()
        for slot in mv._recording_controller._slots:
            trigger_fps[slot.serial] = slot.trigger_interval_fps
        print("ACTIVE:", mv.is_recording_active(), flush=True)
        for serial, fps in sorted(trigger_fps.items()):
            print(f"FPS: {serial} {fps}", flush=True)
        self._read_status()
        if when == "abort":
            QTimer.singleShot(int(CLOSE_AT * 1000), self._close_during_recording)

    def _close_later(self):
        QTimer.singleShot(1000, self.close)

    def _close_during_recording(self):
        self._read_status()
        dialog_texts.append(self.multi_view_widget.rec_status_label.text())
        QTimer.singleShot(int(DIALOG_OPEN * 1000), self._answer_yes)
        self.close()
        # close() から戻った直後は「Stopping...」。後始末の通知が処理される前に読む
        self._read_status()

    def _answer_yes(self):
        global dialogs
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            print("NO DIALOG:", box, flush=True)
            return
        dialogs += 1
        self._read_status()
        dialog_texts.append(self.multi_view_widget.rec_status_label.text())
        print("DIALOG:", box.text().replace("\n", " "), flush=True)
        box.button(QMessageBox.StandardButton.Yes).click()

    def closeEvent(self, ev):
        for _ in range(3):
            gc.collect()
        super().closeEvent(ev)


app_main.MainWindow = Driven
app_main.main()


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

# 条件 1: 秒数の並び
seconds = []  # ("starts" か "rec", 値, 読んだ時刻 ns)
for text, t_ns in history:
    if m := re.fullmatch(r"Starts in (\d+) sec", text):
        seconds.append(("starts", int(m[1]), t_ns))
    elif m := re.fullmatch(rf"Recording (\d+) / {DURATION} sec", text):
        seconds.append(("rec", int(m[1]), t_ns))
starts = [v for kind, v, _ in seconds if kind == "starts"]
recs = [v for kind, v, _ in seconds if kind == "rec"]
kinds = [kind for kind, _, _ in seconds]
if not starts or starts != list(range(starts[0], 0, -1)):
    problems.append(f"starts values={starts}")
if not recs or recs != list(range(len(recs))):
    problems.append(f"recording values={recs}")
if kinds != ["starts"] * len(starts) + ["rec"] * len(recs):
    problems.append("starts/recording order")
rec0_ns = next((t for kind, v, t in seconds if kind == "rec" and v == 0), None)
if rec0_ns is None:
    problems.append("no 'Recording 0'")

# 条件 3・4: 表示の終わり方
texts = [text for text, _ in history]
if when == "normal":
    if dialogs != 0:
        problems.append(f"dialogs={dialogs}")
    if not recs or recs[-1] not in (DURATION - 1, DURATION):
        problems.append(f"last recording value={recs[-1] if recs else None}")
    last_rec = max((i for i, t in enumerate(texts) if t.startswith("Recording ") and "/" in t), default=None)
    if last_rec is None or "Ready" not in texts[last_rec + 1:]:
        problems.append("no 'Ready' after recording")
else:
    if dialogs != 1:
        problems.append(f"dialogs={dialogs}")
    values = [re.fullmatch(rf"Recording (\d+) / {DURATION} sec", t) for t in dialog_texts]
    print(f"DIALOG TEXTS: {dialog_texts}", flush=True)
    if len(values) != 2 or not all(values) or int(values[1][1]) - int(values[0][1]) < 2:
        problems.append(f"seconds during dialog={dialog_texts}")
    if "Stopping..." not in texts:
        problems.append("no 'Stopping...'")
    else:
        after = texts[texts.index("Stopping...") + 1:]
        if any(re.match(r"Starts in|Recording \d", t) for t in after):
            problems.append(f"seconds after 'Stopping...'={after}")

# 条件 2・3・5: ファイル
folders = list(Path("captures").iterdir()) if Path("captures").is_dir() else []
csvs = sorted(folders[0].glob("*.csv")) if folders else []
if len(csvs) != 8:
    problems.append(f"csv files={len(csvs)}")
for path in csvs:
    serial = path.stem[3:]
    lines = path.read_text().splitlines()[1:]
    rows = len(lines)
    frames = (_mp4_frames if fmt == "mp4" else _raw_frames)(serial, folders[0])
    fps = trigger_fps.get(serial)
    diff = None
    if rows and rec0_ns is not None:
        diff = (rec0_ns - int(lines[0].split(",")[1])) / 1e9
    diff_text = "none" if diff is None else f"{diff:+.3f}s"
    print(f"FILE: {serial} fps={fps} video={frames} csv={rows} rec0-first_row={diff_text}", flush=True)
    if diff is None or abs(diff) > 0.5:
        problems.append(f"{serial} rec0-first_row={diff_text}")
    if frames != rows:
        problems.append(f"{serial} video={frames} csv={rows}")
    if when == "normal" and (fps is None or frames < DURATION * fps):
        problems.append(f"{serial} frames={frames} fps={fps}")
os.chdir("/")
print("RESULT:", "FAIL " + "; ".join(problems) if problems else "PASS", flush=True)
