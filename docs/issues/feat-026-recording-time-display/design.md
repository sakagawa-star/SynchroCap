# feat-026: 録画の秒数の表示 機能設計書

## 1. 対応要求マッピング

| 要求ID | 設計セクション |
|--------|---------------|
| FR-001 開始までの残り秒数 | 4.1、4.2、4.3 |
| FR-002 録画が始まったことの表示 | 4.1、4.2、4.3 |
| FR-003 録画中の秒数 | 4.1、4.2、4.3 |
| FR-004 秒数の表示の終わり | 4.3 |
| FR-005 閉じる確認の表示中の秒数 | 4.3 |
| FR-006 準備が開始予定時刻に間に合わなかった場合 | 4.2、4.3 |

## 2. システム構成

### 変更するファイル

| ファイル | 変更内容 |
|----------|----------|
| `src/synchroCap/recording_controller.py` | 開始予定時刻を単調時計でも覚え、経過秒数を返す `get_elapsed_s()` を追加 |
| `src/synchroCap/ui_multi_view.py` | 秒数を文字にする関数 `format_recording_time()` と、録画中だけ動くタイマーを追加 |
| `tests/test_recording_time_display.py`（新規） | 自動テスト |
| `docs/issues/feat-026-recording-time-display/experiments/check_time_display.py`（新規） | カメラを使う確認のスクリプト |
| `docs/requirements.md` 4.3、`docs/feature_design.md` 3.1・6.2・11.1 | 基盤の文書への反映（実装前に保存済み） |

### 呼び出しの方向

`MultiViewWidget` → `RecordingController`。逆向きの通知は既存のまま（状態が変わったときのコールバックと Qt の Signal）。

## 3. 技術スタック

Python 3.10、PySide6 6.8.3（`QTimer`）、標準ライブラリの `math`・`time`。新しいライブラリはない。

## 4. 各機能の詳細設計

コード例は意図を伝えるためのもの。

### 4.1 経過秒数（`RecordingController`）

#### データフロー

- 入力: `_start_delay_s`（float、1.0〜86400.0 秒）
- 中間: `_start_monotonic`（float、`time.monotonic()` と同じ基準の秒。初期値 0.0）
- 出力: `get_elapsed_s()` の戻り値（float、秒）。開始予定時刻より前は負

#### 処理ロジック

1. `__init__` の `self._host_target_ns: int = 0` の次の行に `self._start_monotonic: float = 0.0` を追加する
2. `_calculate_and_schedule()` で `_host_target_ns` を計算する行の直後に追加する

   ```python
   self._host_target_ns = time.time_ns() + int(self._start_delay_s * 1_000_000_000)
   self._start_monotonic = time.monotonic() + self._start_delay_s  # 画面の秒数の表示用（feat-026）
   ```

3. 公開メソッドを `is_recording()` の後に追加する

   ```python
   def get_elapsed_s(self) -> float:
       """開始予定時刻からの経過秒数を返す。開始前は負（feat-026）。録画中（RECORDING）にだけ意味がある"""
       return time.monotonic() - self._start_monotonic
   ```

録画の開始・終了を決める計算（`_host_target_ns`、各ワーカーの `end_time`）は変えない。

#### エラーハンドリング・境界条件

- 例外を出す処理はない
- 録画を一度もしていないときに呼ぶと、意味のない正の値を返す。画面側は状態が RECORDING の間しか呼ばない（4.3）
- 2 回目以降の録画では、`prepare()` のたびに新しい値に置き換わる

### 4.2 文字にする関数（`ui_multi_view.py`）

モジュールの先頭の関数として、`MAX_SLOTS`・`GRID_COLUMNS` の定義の後、`_SlotListener` の前に追加する。`import math` を `import os` の前に追加する。

```python
def format_recording_time(elapsed_s: float, duration_s: int) -> str:
    """Status 欄に出す秒数の文字を返す。elapsed_s は開始予定時刻からの秒数で、開始前は負（feat-026）"""
    if elapsed_s < 0:
        return f"Starts in {math.ceil(-elapsed_s)} sec"
    return f"Recording {min(int(elapsed_s), duration_s)} / {duration_s} sec"
```

| `elapsed_s` | `duration_s` | 戻り値 |
|---|---|---|
| -9.7 | 30 | `Starts in 10 sec` |
| -1.0 | 30 | `Starts in 1 sec` |
| -0.01 | 30 | `Starts in 1 sec` |
| 0.0 | 30 | `Recording 0 / 30 sec` |
| 12.9 | 30 | `Recording 12 / 30 sec` |
| 30.4 | 30 | `Recording 30 / 30 sec` |
| 3599.9 | 3600 | `Recording 3599 / 3600 sec` |

録画スレッドは予定より少し遅れて終わる（実測で 0.1〜0.5 秒）ので、`min()` で録画の長さを超えないようにする。

### 4.3 表示の更新（`MultiViewWidget`）

#### 処理ロジック

1. `__init__` で、`self._ptp_timer.timeout.connect(...)` の次にタイマーを作る

   ```python
   self._rec_time_timer = QTimer(self)
   self._rec_time_timer.setInterval(100)
   self._rec_time_timer.timeout.connect(self._update_recording_time)
   ```

2. `_update_recording_ui()` の先頭の `setText(message)` を、次のように変える。後ろの IDLE・ERROR の分岐は変えない

   ```python
   if state == RecordingState.RECORDING:
       self._update_recording_time()
       self._rec_time_timer.start()
   else:
       self._rec_time_timer.stop()
       self.rec_status_label.setText(message)
   ```

3. 次のメソッドを `_update_recording_ui()` の後に追加する

   ```python
   def _update_recording_time(self) -> None:
       """Status 欄の秒数を更新する（feat-026）"""
       elapsed_s = self._recording_controller.get_elapsed_s()
       self.rec_status_label.setText(format_recording_time(elapsed_s, self.rec_duration_sec.value()))
   ```

4. `request_recording_stop()` の `setText("Stopping...")` の直前に `self._rec_time_timer.stop()` を追加する

録画の長さは `rec_duration_sec` の値を使う。録画中はこの欄が無効で、値は変わらない。

#### 前提にしている動き

- `start()` は録画スレッドを動かした直後に状態を RECORDING にする。メインスレッドからの通知なので、`_update_recording_ui()` はその場で呼ばれる。よって開始待ちの間も、状態は RECORDING で、タイマーが動いている
- 状態 STOPPING・IDLE の通知は監視スレッドから届き、メインスレッドで順番に処理される。タイマーもメインスレッドで動くので、止めた後に秒数で上書きされることはない
- 確認ダイアログ（`QMessageBox.question`）は、表示中もメインスレッドのイベント処理を続けるので、タイマーも動く（FR-005）

#### エラーハンドリング・境界条件

- 録画の準備の失敗: 状態が RECORDING にならないので、タイマーは動かない
- `start()` が失敗して ERROR になった場合: `else` の側に入り、タイマーは止まったまま
- 準備が終わった時点で開始予定時刻を過ぎていた場合（FR-006）: `get_elapsed_s()` が 0 以上を返すので、`Starts in` は出ず、その時点の経過秒数の `Recording N / D sec` から始まる。録画の開始・終了の時刻は変えない
- 全カメラの録画が予定より早く終わった場合: STOPPING の通知でタイマーが止まる
- 打ち切りの後: `Stopping...` のまま、`Finalizing...`、`Recording complete` に変わり、ウィンドウが閉じる（feat-025 と同じ）

## 5. 状態遷移

状態と遷移は変えない。Status 欄の表示だけが次のようになる。入力欄・ボタンの有効・無効は変えない。

| 状態 | Status 欄 | 秒数のタイマー |
|---|---|---|
| IDLE | `Ready`（打ち切りの後は `Recording complete`） | 停止 |
| PREPARING | `Preparing N cameras...`、`Waiting for PTP...` で始まる進み具合 | 停止 |
| SCHEDULED | `Scheduled to start in N.Ns`（直後に RECORDING になるため、見えない） | 停止 |
| RECORDING（開始待ち） | `Starts in N sec` | 動作 |
| RECORDING（録画中） | `Recording N / D sec` | 動作 |
| RECORDING（打ち切りを選んだ後） | `Stopping...` | 停止 |
| STOPPING | `Finalizing...` | 停止 |
| ERROR | エラーの内容（直後に `Ready`） | 停止 |

## 6. ファイル・ディレクトリ設計

録画ファイル・設定ファイルの変更はない。

## 7. インターフェース定義

- `RecordingController.get_elapsed_s(self) -> float`（新規、公開）
- `ui_multi_view.format_recording_time(elapsed_s: float, duration_s: int) -> str`（新規、モジュールの関数）
- `MultiViewWidget._update_recording_time(self) -> None`（新規、内部）

## 8. ログ・デバッグ設計

追加・変更しない。

## 9. 確認方法

### 9.1 自動テスト（`tests/test_recording_time_display.py`）

カメラと IC4 のライブラリは使わない。5〜10 は `MultiViewWidget` の代わりに `MagicMock` の stub を `self` に渡し、`MultiViewWidget._update_recording_ui(stub, ...)` の形で呼ぶ。

| # | 内容 | 期待する結果 |
|---|---|---|
| 1 | `format_recording_time()` に 4.2 の表の 7 行を渡す（parametrize） | 表の戻り値 |
| 2 | `time.monotonic` を固定値 100.0 に差し替え、`_start_monotonic = 110.0` で `get_elapsed_s()` | -10.0 |
| 3 | 同じく `_start_monotonic = 88.0` | 12.0 |
| 4 | `_slots = []`、`_start_delay_s = 10.0` で `_calculate_and_schedule()` を呼ぶ（`time.monotonic` は 100.0） | `_start_monotonic` が 110.0、戻り値 True |
| 5 | `_update_recording_ui(stub, RECORDING, "Recording...")` | `_update_recording_time` と `_rec_time_timer.start` が 1 回ずつ呼ばれ、`rec_status_label.setText` は呼ばれない |
| 6 | `_update_recording_ui(stub, STOPPING, "Finalizing...")` | `_rec_time_timer.stop` が呼ばれ、`setText("Finalizing...")`。`_rec_time_timer.start` は呼ばれない |
| 7 | `_update_recording_ui(stub, IDLE, ...)` と `(stub, ERROR, ...)`（parametrize） | `_rec_time_timer.stop` と `_on_recording_finished` が 1 回ずつ呼ばれる |
| 8 | `request_recording_stop(stub)` | `_rec_time_timer.stop` が呼ばれ、その後に `setText("Stopping...")` |
| 9 | `_update_recording_time(stub)`（`get_elapsed_s` は 12.3、`rec_duration_sec.value` は 30 を返す） | `setText("Recording 12 / 30 sec")` |
| 10 | `_rec_time_timer` を `MagicMock`、`get_elapsed_s` の戻り値を 2.3、`rec_duration_sec.value` を 30 とし、stub の `_update_recording_time` に本物の処理（`functools.partial(MultiViewWidget._update_recording_time, stub)`）を入れて `_update_recording_ui(stub, RECORDING, "Recording...")` を呼ぶ（準備が間に合わなかった場合） | `setText` の最初で唯一の呼び出しが `"Recording 2 / 30 sec"` |

全テスト（`micromamba run -n SynchroCap pytest -v`）を実行し、出力を `tests/results/feat-026_test_result.txt` に保存する。

### 9.2 カメラを使う確認（Claude Code が実行。画面なし）

`experiments/check_time_display.py` を作る。設定のコピー、画面なしの起動、カメラの選択は `docs/issues/feat-025-abort-recording-on-close/experiments/close_while_recording.py` と同じ方法にする。8 台を使い、Start after 5 秒・Duration 10 秒で、Status 欄の文字を 50 ミリ秒ごとに読み、変わるたびに文字と時刻（`time.time_ns()`）を記録する。

| 条件 | 回数 | 操作 |
|---|---|---|
| mp4 normal | 2 | 最後まで録画し、終わって 1 秒後に閉じる |
| raw normal | 2 | 同上 |
| mp4 abort | 2 | Start の 8 秒後に閉じ、本物の確認ダイアログ（`QMessageBox.question`）を 3 秒開いたまま Yes を選ぶ |

トリガーの fps は、Start ボタンを押した直後（`rec_start_button.click()` が戻った後）に `multi_view_widget._recording_controller._slots` の各要素の `serial` と `trigger_interval_fps` を読んで記録し、出力にも出す。カメラの設定は変えない。

ダイアログは、`QTimer` で 3 秒後に `QApplication.activeModalWidget()` の Yes ボタンを押して答える。

Start after 5 秒に対して、時刻を決めた後の準備は 1 秒未満（2027-01-02 の 8 台の録画で約 0.3 秒）なので、FR-006 の場合には当たらない。FR-006 は自動テスト 10 で確かめる。

合格の条件（全 6 回）:

1. 秒数の表示が `Starts in` の値は 1 ずつ減って 1 で終わり、続く `Recording` の値は 0 から 1 ずつ増え、飛びや戻りがない
2. `Recording 0 / 10 sec` に変わった時刻と、CSV の最初の行の撮影時刻との差が、8 台とも 0.5 秒以内
3. normal では `Recording` の最後の値が 9 か 10 で、その後に `Ready` になる（`Finalizing...` は短いので、読めなくてもよい）。8 台それぞれのフレーム数が「10 秒 × そのカメラのトリガーの fps」以上（30 fps なら 300、50 fps なら 500）
4. abort では、ダイアログの表示中に秒数が 2 以上進み、`Stopping...` の後に `Starts in`・`Recording N` の表示が出ない
5. 映像のフレーム数と CSV の行数が一致する
6. 終了コード 0。`Traceback`・`Error calling Python override`・`Library.init was not called` の表示、コアダンプ、残った ffmpeg がない

CSV の撮影時刻はカメラの時計（PTP で PC の時計に同期）の値で、`time.time_ns()` と同じ基準（UTC の 1970 年からのナノ秒）。録画の前に測る両者の差（`delta_ms`）は数ミリ秒なので、判定に影響しない。

### 9.3 本物の画面での確認（ユーザーが実行）

ふだんどおりに 1 回録画し、Status 欄に秒数が出て、読めることを見る。閉じる操作のタイミングや設定の指定はない。

## 10. 設計判断

| 判断 | 採用 | 却下した案と理由 |
|---|---|---|
| 秒数の計算元 | 開始予定時刻（単調時計） | PC の時刻（`_host_target_ns`）: 録画中に時計が直されると秒数が飛ぶ。最初のフレームが届いた時刻: 8 台のどれを基準にするかの決めごとが要り、開始待ちの残り秒数は結局予定から計算する |
| 表示を更新する側 | 画面側のタイマー | 録画スレッドから通知する: 録画の処理に余計な仕事が増える |
| 更新の間隔 | 100 ミリ秒 | 1 秒: 開始の切り替わりが最大 1 秒遅れる |
| 開始待ちを状態 SCHEDULED にする | しない | 録画スレッドは待ち時間の前から動いていて、`is_recording()`・feat-025 の打ち切りが今の状態に依存する。状態を変えずに、表示だけで区別できる |
| 経過と残りのどちらを出すか | 経過秒数と録画の長さを並べる | 残りだけ: 録画の何秒目かが分からない |
| 秒か分:秒か | 秒 | 分:秒: Start after・Duration の入力欄が秒なので、単位をそろえる |
