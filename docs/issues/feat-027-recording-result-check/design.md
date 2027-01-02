# feat-027: 録画の結果の確認 機能設計書

コード例は、設計の意図を示すもの。名前・処理の順番・文言は、この設計書のとおりにする。

## 1. 対応要求マッピング

| 要求 | 設計 |
|------|------|
| FR-001 | 4.1〜4.6 |
| FR-002・FR-003 | 4.7 |
| FR-004 | 4.3・4.4 |
| FR-005 | 4.2 |
| FR-006 | 4.3 |

## 2. システム構成

| ファイル | 変更 |
|---------|------|
| `src/synchroCap/recording_controller.py` | 問題を記録し、録画の後に確認する |
| `src/synchroCap/ui_multi_view.py` | 問題があればダイアログを出す |
| `tests/test_recording_result.py` | 新規（9.1） |
| `tests/test_recording_abort.py`、`tests/test_recording_time_display.py` | 偽の部品だけを合わせる（9.1） |

呼び出しの向きは今までと同じで、画面 → `RecordingController`。`mainwindow.py` は変えない。

## 3. 技術スタック

Python 3.10、PySide6、imagingcontrol4、標準ライブラリ（`subprocess`）。外部プログラムは ffmpeg と、それに付属する `ffprobe`（開発機では `/usr/local/bin/ffprobe`）。追加のライブラリはない。

## 4. 詳細設計

### 4.1 問題の記録

`RecordingSlot` の最後に追加する。

```python
    # 録画の結果の確認（feat-027）
    problems: List[str] = field(default_factory=list)
    last_frame_number: int = 0  # 最後に受け取ったフレームの番号
    missing_count: int = 0      # 番号の抜けの合計
```

`RecordingController` に追加する。

- 定数: `SHORTAGE_TOLERANCE_S = 0.1`、`STOP_MARGIN_S = 1.0`、`CHECK_TIMEOUT_S = 5.0`。使わなくなる `FFMPEG_FLUSH_INTERVAL` と `RAW_FLUSH_INTERVAL` は消す（4.3）
- 属性: `_problems: List[str] = []`、`_stop_elapsed_s: Optional[float] = None`。`prepare()` の `self._stop_event.clear()` の直後で、どちらも初期値に戻す
- 公開メソッド:
  - `get_problems() -> List[str]`: 直前の録画の問題。1 台 1 行。なければ空のリスト。`self._problems` の複製を返す
  - `get_output_dir() -> Optional[Path]`: `self._output_dir` を返す
- 内部メソッド:

```python
    def _add_problem(self, slot: RecordingSlot, problem: str) -> None:
        """録画の問題を記録する（feat-027）"""
        slot.problems.append(problem)
        self._log(f"[{slot.serial}] Warning: {problem}")
```

`problems` に書くのは、録画スレッド（そのカメラの分だけ）と、全録画スレッドが終わった後の監視スレッドだけで、同時には書かない。画面が `get_problems()` を呼ぶのは IDLE の通知の後なので、排他は要らない。

### 4.2 CSV を作れないとき（FR-005）

`_setup_recording()` の CSV の `except Exception as e:` の中を、次に変える。

```python
                self._set_error(f"Failed to create CSV for {slot.serial}: {e}")
                return False
```

同じ `try` の中で、見出しの `writerow()` の直後に `slot.csv_file.flush()` を加える。`writerow()` だけではデータがバッファに残り、容量不足などに気づけないため。見出しの書き込みに失敗した場合も、ここに入る。開いたファイルは、`_abort_prepare()` が呼ぶ `_cleanup()` が閉じる。

### 4.3 録画スレッド（FR-004・FR-006）

**`_worker()`**: 例外を問題として記録し、どの終わり方でもカメラを止める。

```python
        try:
            if self._output_format == OutputFormat.RAW:
                self._worker_raw(slot)
            else:
                self._worker_mp4(slot)
        except Exception as e:
            self._add_problem(slot, f"recording stopped by an error: {e}")
        finally:
            self._stop_camera(slot)
```

**`_stop_camera(slot)`（新規）**: `_worker_mp4()` と `_worker_raw()` の最後にある、`acquisition_stop()` と `stream_stop()` の 2 つの `try` を、中身を変えずにここへ移す。両方のワーカーから元の 2 つを消す。「ffmpeg の入力の flush または Raw ファイルを閉じる → 撮影を止める → ストリームを止める」の順番は変わらない。`Recording finished` のログは各ワーカーに残すので、撮影を止める前に出るようになる。

**撮影を始められないとき**（両方のワーカー）: `self._log(...)` を `self._add_problem(slot, f"failed to start acquisition: {e}")` に変え、今までどおり `return` する。

**`_worker_mp4()` のループの中**:

- ffmpeg が終わっていたとき: `self._log(...)` を `self._add_problem(slot, "ffmpeg stopped during recording")` に変え、今までどおり `break` する
- フレームを受け取った後（`# CSV記録` から `buf.release()` まで）を、次に置き換える

```python
            try:
                output_stream.write(buf.numpy_wrap().tobytes())
                output_stream.flush()
                slot.frame_count += 1
                self._record_csv(slot, buf)
            except (OSError, ValueError) as e:
                self._add_problem(slot, f"failed to write video: {e}")
                break
            finally:
                buf.release()
```

`flush()` は 1 枚ごとに呼び、成功してから数える。`write()` だけでは、データが Python の中のバッファに残っていることがあり、後の書き出しに失敗すると、保存されていないフレームの行が CSV に残るため。1 枚は約 2 MB で、バッファ（8 KB）より大きく、`write()` の中で直接書き出される。このため `flush()` を毎回呼んでも、書き出しの回数は増えない。

**`_worker_raw()` のループの中**:

- `# CSV記録` の `if` のブロックを消す
- `arr = buf.numpy_wrap()` から、ループの最後の `buf.release()` までを `try: ... finally: buf.release()` で囲み、途中の `buf.release()` 3 か所（ファイルを開けないとき、書き込みの失敗、ループの最後）を消す
- `slot.raw_file.write(payload)` の直後に `slot.raw_file.flush()`、`slot.frame_count += 1`、`self._record_csv(slot, buf)` の順に並べ、`RAW_FLUSH_INTERVAL` ごとの `flush()` を消す
- ファイルを開けないとき: `self._log(...)` を `self._add_problem(slot, f"failed to open raw file {raw_filename}: {e}")` に変える
- 書き込みの失敗: `self._log(...)` を `self._add_problem(slot, f"failed to write video: {e}")` に変える
- Raw ファイルを閉じるのに失敗したとき（ファイルの切り替え、ワーカーの最後、`_cleanup()` の 3 か所）: `self._log(...)` を `self._add_problem(slot, f"failed to close raw file: {e}")` に変える
- ファイルの切り替えで閉じるのに失敗したときは、問題を記録した後、`slot.raw_file = None` にして `break` する。次のファイルへは進まない

### 4.4 CSV の記録とフレームの欠け（FR-004）

`_worker()` の前に追加する。

```python
    def _record_csv(self, slot: RecordingSlot, buf: ic4.ImageBuffer) -> None:
        """書き込みの済んだフレームを CSV に記録し、番号の抜けを数える（feat-027）

        失敗したら、そのカメラの CSV への記録をやめる。続けると、後の行が映像とずれるため。
        """
        if slot.csv_writer is None:
            return
        try:
            md = buf.meta_data
            number = md.device_frame_number
            slot.csv_buffer.append([f"{number:05}", md.device_timestamp_ns])
            if number > slot.last_frame_number + 1:
                slot.missing_count += number - slot.last_frame_number - 1
            slot.last_frame_number = number
            if len(slot.csv_buffer) >= self.CSV_FLUSH_INTERVAL:
                slot.csv_writer.writerows(slot.csv_buffer)
                slot.csv_buffer.clear()
                slot.csv_file.flush()
        except Exception as e:
            self._add_problem(slot, f"failed to write CSV: {e}")
            slot.csv_writer = None
            slot.csv_buffer.clear()
```

- 呼ぶのは、映像の書き込みが成功した後だけ。映像が先、CSV が後なので、映像にないフレームの行はできない
- フレーム番号は撮影の開始で 1 から始まる（2026-12-31 の 1 時間の録画で、8 台とも 1〜108,006 以上まで一巡せずに続いた）。1 枚目が 1 でなければ、その前の分も欠けとして数える
- CSV への記録をやめた後は、欠けを数えない。そのカメラは、すでに問題ありになっている

### 4.5 録画の後の確認（FR-001）

`_cleanup()` を次のように変える。

1. CSV を閉じる処理の失敗: `self._log(...)` を `self._add_problem(slot, f"CSV close error: {e}")` に変える
2. 全カメラの後始末のループが終わった後、レポート出力の前に、次を加える。MP4 の確認は、全カメラの ffmpeg が終わってから始め、8 台合計で `CHECK_TIMEOUT_S` 秒までにする

```python
        if wait_until_saved:
            deadline = time.monotonic() + self.CHECK_TIMEOUT_S
            for slot in self._slots:
                self._check_frame_count(slot)
                if self._output_format == OutputFormat.MP4:
                    self._check_mp4(slot, deadline)
```

3. レポート出力の `for` の後、`self._slots = []` の前で、次を行う

```python
        self._problems = [f"{slot.serial}: {'; '.join(slot.problems)}" for slot in self._slots if slot.problems]
```

`wait_until_saved` が False になるのは、準備の失敗の後始末だけで、このときは確認しない。

```python
    def _check_frame_count(self, slot: RecordingSlot) -> None:
        """フレームの欠けと、枚数の不足を調べる（feat-027）"""
        if slot.missing_count > 0:
            self._add_problem(slot, f"{slot.missing_count} frames are missing")
        recorded_s = self._duration_s
        if self._stop_elapsed_s is not None:
            recorded_s = min(recorded_s, self._stop_elapsed_s - self.STOP_MARGIN_S)
        # 1e-6 は、小数の計算の誤差で 1 枚ずれるのを防ぐ
        needed = (recorded_s - self.SHORTAGE_TOLERANCE_S) * slot.trigger_interval_fps - 1e-6
        if slot.frame_count + slot.missing_count < needed:
            expected = math.ceil(recorded_s * slot.trigger_interval_fps - 1e-6)
            self._add_problem(slot, f"only {slot.frame_count} of {expected} frames were recorded")

    def _check_mp4(self, slot: RecordingSlot, deadline: float) -> None:
        """MP4 の枚数が、録画した枚数と同じかを調べる（feat-027）"""
        if slot.frame_count == 0:
            return
        count = self._count_mp4_frames(slot.output_path, deadline - time.monotonic())
        if count is None:
            self._add_problem(slot, "the MP4 file could not be read")
        elif count != slot.frame_count:
            self._add_problem(slot, f"the MP4 file has {count} frames, but {slot.frame_count} were recorded")

    def _count_mp4_frames(self, path: Path, timeout_s: float) -> Optional[int]:
        """MP4 の枚数を ffprobe で読む。timeout_s 秒以内に読めなければ None（feat-027）"""
        if timeout_s <= 0:
            self._log(f"Warning: no time left to check {path}")
            return None
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=nb_frames", "-of", "csv=p=0", str(path)],
                capture_output=True, text=True, timeout=timeout_s,
            )
            return int(result.stdout)
        except Exception as e:
            self._log(f"Warning: could not count the frames of {path}: {e}")
            return None
```

- `needed` は整数に丸めずに比べる。丸めると、1 fps・1 秒の録画で 0 になり、0 枚を見逃す。`expected` は、時刻 0 に 1 枚目を撮るので切り上げる。`import math` を加える
- 1 台の `ffprobe` が応答しないと、残りの時間を使い切り、後のカメラも「読めない」になる。正常なファイルを読めないと出すことはあるが、逆はない。詳しい理由はターミナルに出る
- `ffprobe` は MP4 の目次だけを読む。実測は、906 枚のファイルで 0.003 秒。途中で切れたファイルでは出力が空になり、`int()` の失敗で None になる
- `_wait_ffmpeg()` の終了コードのログは、`slot.frame_count > 0` のとき `self._add_problem(slot, f"ffmpeg exited with code {code}")` に変え、0 のときは今までどおりログだけにする。1 枚も入れずに打ち切ったときの終了コードを、問題にしないため。1 枚も撮れなかった失敗は、枚数の不足で見つかる

**打ち切った時点の記録**: `request_stop()` の `self._stop_event.set()` の前に、次を加える。2 回呼ばれても、最初の時点を残す。

```python
        if self._stop_elapsed_s is None:
            self._stop_elapsed_s = self.get_elapsed_s()
```

開始の前の打ち切りでは負の値になり、`needed` も負なので、不足にならない。

### 4.6 録画の終わりの通知

`_monitor_completion()` の最後の通知の文言を、問題があれば `"Recording finished with problems"`、なければ今までどおり `"Recording complete"` にする。状態はどちらも IDLE にする。

### 4.7 画面（FR-002・FR-003）

`MultiViewWidget._update_recording_ui()` の IDLE の枝を、次に変える。

```python
        if state == RecordingState.IDLE:
            self._show_recording_problems()
            self._on_recording_finished()
```

```python
    def _show_recording_problems(self) -> None:
        """直前の録画に問題があれば、ダイアログで知らせる（feat-027）"""
        problems = self._recording_controller.get_problems()
        if not problems:
            return
        QMessageBox.warning(
            self,
            "Recording Problems",
            "The recording finished, but there were problems.\n\n"
            + "\n".join(problems)
            + f"\n\nFolder: {self._recording_controller.get_output_dir()}",
        )
```

ダイアログを先に出し、OK の後に `_on_recording_finished()` を呼ぶ。逆にすると、打ち切りのときに、ダイアログを出している間にウィンドウが閉じる。

閉じるかどうかの確認ダイアログ（feat-025）を出している間に録画が終わり、問題があれば、問題のダイアログがその上に出る。OK の後は、確認ダイアログの答えに従う（feat-025 の FR-007 と同じ）。

### 4.8 エラー処理と境界条件

| 状況 | 動作 |
|------|------|
| 1 枚も届かない（30 秒、30 fps） | `only 0 of 900 frames were recorded`。MP4 は調べない |
| ffmpeg が途中で落ちた | `ffmpeg stopped during recording` または `failed to write video`、終了コード、MP4 が読めない、枚数の不足が並ぶ。まとめずにそのまま出す |
| ディスクがいっぱい | 映像・CSV・終了コードのうち、失敗したものが出る |
| 録画は正常で、`ffprobe` がない | `the MP4 file could not be read`。詳しい理由はターミナルに出る |
| Duration 1 秒（最小）、30 fps | 27 枚未満で不足になる |
| 8 台とも問題 | 8 行 |

## 5. 状態遷移

状態と遷移は変えない。問題があっても、終わりは IDLE にする。`ERROR` は今までどおり、準備の失敗の通知にだけ使う。ダイアログが出ている間の Status 欄は `Recording finished with problems` で、Start などのボタンは無効のまま。OK の後に `Ready` に戻る。

## 6. ファイル

出力ファイルの場所・名前・形式は変えない。設定の項目も増やさない。

## 7. インターフェース

追加する公開メソッドは、4.1 の `get_problems()` と `get_output_dir()` だけ。

## 8. ログ

問題は `[RecordingController] [{番号}] Warning: {理由}` の形で、起きたときにターミナルに出す。既存の `CSV close error`・`failed to close raw file`・`ffmpeg exited with code` の文言は残る。

## 9. 確認方法

### 9.1 自動テスト（`tests/test_recording_result.py`）

カメラ、IC4 のライブラリ、ffmpeg は使わない。偽の部品は `tests/test_recording_abort.py` のもの（`Recording`、`FakeSink` など）を参考に、このファイルの中に作る。偽のカメラは 30 fps とし、フレームは必要な枚数をすぐに出す。`_count_mp4_frames` は、指示しない限り、録画枚数と同じ値を返す関数に差し替える。

| # | 条件 | 期待する結果 |
|---|------|-------------|
| 1 | 2 台、正常。MP4 と Raw | `get_problems()` が空。通知は `Recording complete`。CSV の行数 = 録画枚数 |
| 2 | 1 台目の `acquisition_start()` が失敗。MP4 と Raw | 1 台目だけが一覧に入り、`failed to start acquisition` がある。2 台目は予定枚数以上 |
| 3 | 1 台目の ffmpeg が途中で終わる（`poll()` が 1 を返す） | 1 台目だけ、`ffmpeg stopped during recording` |
| 4 | 1 台目の映像の書き込みが、5 枚目で `BrokenPipeError`・`OSError` | 1 台目だけ、`failed to write video`。CSV は 4 行。バッファはすべて `release()` され、2 台目の終わりより前に 1 台目の撮影が止まる |
| 5 | 1 台目の `numpy_wrap()` が `RuntimeError` | 1 台目だけ、`recording stopped by an error`。バッファは `release()` され、撮影とストリームが止まる |
| 6 | 1 台目の CSV の `writerows()` が 2 回目（11〜20 行目）で失敗。MP4 と Raw | 1 台目だけ、`failed to write CSV`。CSV は 10 行で、1〜10 枚目の番号と時刻。映像は予定枚数以上 |
| 7 | 1 台目の 3 枚目の `meta_data` の読み取りが失敗（MP4） | 1 台目だけ、`failed to write CSV`。映像は予定枚数以上。CSV は 0 行（4.4 のとおり、まだ書いていない 2 行も捨てる） |
| 8 | 1 台目のフレーム番号が 1, 2, 5, 6… | 1 台目だけ、`2 frames are missing` |
| 9 | 1 台目のフレーム番号が 4 から始まる | 1 台目だけ、`3 frames are missing` |
| 10 | 1 台目に 1 枚も届かない。Duration 1 秒 | 1 台目だけ、`only 0 of 30 frames were recorded` |
| 11 | `_check_frame_count()` を直接呼ぶ。Duration 30 秒、30 fps で、897 枚・896 枚 | 897 枚は問題なし、896 枚は `only 896 of 900` |
| 12 | 同じく、打ち切り。経過 −5.0 秒・1.0 秒で 0 枚、経過 11.0 秒で 297 枚・296 枚 | 296 枚だけ問題あり |
| 12a | 同じく、1 fps。Duration 1 秒で 0 枚・1 枚。打ち切りの経過 1.5 秒で 0 枚・1 枚、経過 1.05 秒で 0 枚 | 1 つ目と 3 つ目（0 枚）だけが `only 0 of 1`。ほかは問題なし |
| 13 | 1 台目の ffmpeg の終了コードが 1。録画枚数が 1 以上と 0 | 1 以上なら `ffmpeg exited with code 1`。0 なら一覧に終了コードは入らない |
| 14 | `_count_mp4_frames` が None、または録画枚数 − 1 を返す | `could not be read`、`has N frames, but M were recorded` |
| 15 | `_count_mp4_frames()` を直接呼ぶ。`subprocess.run` を差し替え、`"906\n"`、空の出力、`TimeoutExpired`、`FileNotFoundError`。別に、残り時間 0 | 906、None、None、None。残り時間 0 では `subprocess.run` を呼ばずに None |
| 15a | 8 台。`CHECK_TIMEOUT_S` を 0.3 に変え、`subprocess.run` を、渡された `timeout` 秒だけ待って `TimeoutExpired` を出す関数に差し替える | 確認の合計が 0.3 秒以上 1.0 秒未満。8 台とも `could not be read` |
| 15b | 1 台目の Raw ファイルを、`write()` は成功し、5 回目の `flush()` が `OSError` になるものに差し替える | 1 台目だけ、`failed to write video`。CSV は 4 行 |
| 15c | `frames_per_file` を 5 にし、1 台目の最初の Raw ファイルの `close()` を `OSError` にする | 1 台目だけ、`failed to close raw file`。CSV は 5 行で、2 つ目の Raw ファイルができない。2 台目は予定枚数以上 |
| 16 | CSV を作れない（同じ名前のフォルダを先に作る代わりに、`open` を差し替える） | `prepare()` が False。エラーに `Failed to create CSV for` と番号。状態は IDLE。次の正常な `prepare()` は True |
| 16a | 1 台目の CSV の、見出しの後の `flush()` が `OSError` | #16 と同じ。どのカメラの `acquisition_start()` も呼ばれない |
| 17 | 問題のある録画の後に、正常な録画 | 2 回目の `get_problems()` は空 |
| 18 | `_update_recording_ui(IDLE)`。問題なし・あり | なし: ダイアログ 0 回。あり: `QMessageBox.warning` が 1 回、本文に全行とフォルダ。どちらも `_on_recording_finished()` が 1 回で、ダイアログの後 |

既存のテストで変えてよいのは次だけ。確かめている内容は弱めない。

- `tests/test_recording_abort.py`: `_count_mp4_frames` を差し替える（`subprocess.Popen` の偽物が ffprobe の起動にも使われるため）。`test_raw_close_failure` では、消した定数 `RAW_FLUSH_INTERVAL` を差し替える行とその上のコメントを消す（1 台目は次の `flush()` で録画をやめるが、終わりに閉じる処理も失敗し、確かめている文言は出る）。別のプロセスで動く #16 は変えない
- `tests/test_recording_time_display.py` の `test_end_states_stop_timer`: `stub._show_recording_problems` は MagicMock が自動で作るので、変更なしで通る。通らない場合は中断して報告する

全テストの出力を `tests/results/feat-027_test_result.txt` に保存する。

### 9.2 カメラ 8 台を使う確認（Claude Code が実行。画面なし）

確認用のスクリプトを `experiments/check_result.py` に作る。画面を使わず、`RecordingController` を動かす。

| # | 条件 | 合格の条件 |
|---|------|-----------|
| A | 8 台、30 fps、MP4、10 秒を 5 回。Raw、5 秒を 1 回 | 全回で問題が空。CSV の行数 = 録画枚数 = MP4 の枚数 |
| B | 1 台だけ、30 fps、MP4、5 秒を 5 回 | 同じ。準備が速くて末尾の余りが少ない条件で、誤って不足と出ないことを見る |
| C | 8 台、MP4、10 秒。開始の 3 秒後に、スクリプトが自分で起動した 1 台分の ffmpeg を止める | 止めたカメラだけが一覧に入る。ほかの 7 台は A の条件を満たす |
| D | A の録画の終わりの通知までの時間 | `Finalizing...` から IDLE までのうち、`_check_mp4()` の合計が 5 秒以内 |

A で `05520128` に bug-015 の現象（0 枚）が起きた回は、そのカメラが `only 0 of ...` と出れば、検出の成功として記録し、別にもう 1 回行う。

### 9.3 本物の画面での確認（ユーザーが実行）

ふだんどおり 1 回録画し、ダイアログが出ずに `Ready` に戻ることを見る。

## 10. 設計判断

| 判断 | 採用 | 却下した案と理由 |
|------|------|------------------|
| CSV と映像の対応 | 映像の後に CSV に書き、CSV が失敗したら CSV だけをやめる | CSV に映像の番号の列を足す: 列が変わり、既存のツールに影響する。行の順番で対応が保証されれば要らない |
| CSV が途中で失敗したとき | 映像は続ける | 録画をやめる: 残りの映像まで失う |
| CSV を最初に作れないとき | 録画を始めない | 警告だけで続ける（feat-001 の要求 3.2）: 撮影時刻のない映像になり、カメラ間の対応が取れない。**feat-001 の要求 3.2 の「オープン失敗: 録画は継続」は、本案件で置き換える** |
| 不足の許容 | 0.1 秒分 | 0 枚: いまの録画の終わりは枚数ではなく時計で決まり、末尾の余裕がカメラの台数で変わるため、正常な録画で誤って知らせるおそれがある。全カメラを同じ枚数で終える案件で見直す |
| 問題があったときの状態 | IDLE | ERROR: 準備の失敗に使っていて、後始末が終わったことを表さない |
| MP4 の枚数の数え方 | 目次の `nb_frames` | 全フレームの読み込み（`-count_frames`）: 長い録画で時間がかかる |

## 11. ほかの文書と案件への反映

### 11.1 完了するときに変える文書

- `docs/requirements.md`: 1.3 と 6 章の対象外から「録画成否判定」を消し、対象に「録画の結果の確認（feat-027）」を加える。5.2 の「ffmpeg 異常終了検知時は早期停止」の後に「映像の書き込みが済んだフレームだけを CSV に記録する（feat-027）」を加える。4.4 として「録画に問題があれば、録画の後にカメラの番号と理由をダイアログで出す。詳細は本案件の要求仕様書」を加える。5.6 の録画中の終了に「問題があれば、OK を押した後に終わる」を加える
- `docs/feature_design.md`: 3.1 に新しいメソッド、3.2 に新しい 3 項目、4.3 に録画の後の確認、6.2 にダイアログが出ている間の表示を加える。12.3 から `FFMPEG_FLUSH_INTERVAL` を消す。9.1 の表に「CSV ファイルを作れない: 全体中止」を加える。9.2 の「フレーム書き込み失敗: Warning出力、継続」を「該当カメラのみ早期停止」に直し（今のコードも早期停止）、「CSV への記録の失敗: 該当カメラの CSV だけをやめ、映像は継続」と「どれも録画の後にダイアログで知らせる」を加える
- `docs/issues/feat-001-csv-frame-timestamp-logging/requirements.md` 3.2: 「feat-027 で変更」の注記を加える

### 11.2 bug-015 の修正計画への影響

bug-015 は未実装で、同じ関数を変える。本案件を先に実装した場合、bug-015 の `investigation.md` 3.2 のうち次を、bug-015 の実装の前に直す。

- (7): `acquisition_start()` の `try` の中身が、本案件で変わる
- (8): `_discard_test_frame()` の呼び出しの場所の目印（`# CSV記録` の前）がなくなる。`buf is None` の `continue` の直後、新しい `try` の前になる
- (9): フレーム番号の引き算は、2 つのワーカーではなく `_record_csv()` の `number` の計算に入れる。欠けの計算も、引いた後の番号で行う
- 3.3 の例外（試し撮りの最後の 1 枚だけが欠けた）では、本案件の確認で `1 frames are missing` と出る。知らせるかどうかを bug-015 の側で決める
