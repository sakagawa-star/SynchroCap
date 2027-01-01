# feat-025: 録画中の終了 機能設計書

## 1. 対応要求マッピング

| 要求ID | 設計セクション |
|--------|---------------|
| FR-001 終了の確認 | 4.3 |
| FR-002 終了の取り消し | 4.3 |
| FR-003 打ち切りと保存 | 4.1、4.2 |
| FR-004 開始待ちの間の打ち切り | 4.1 |
| FR-005 保存後の自動終了 | 4.2、4.3 |
| FR-006 後始末の間の閉じる操作 | 4.3 |
| FR-007 ダイアログの表示中に録画が終わった場合 | 4.2、4.3 |
| FR-008 録画中でないときの終了 | 4.2、4.3 |

## 2. システム構成

### 変更するファイル

| ファイル | 変更内容 |
|----------|----------|
| `src/synchroCap/recording_controller.py` | 打ち切りの要求 `request_stop()` を追加。2 つの録画ワーカーのループに打ち切りの条件を追加。録画の後始末では、ffmpeg が終わるまで待つようにする |
| `src/synchroCap/ui_multi_view.py` | 録画中かどうかの管理、打ち切りの要求、録画が終わったことの通知を追加 |
| `src/synchroCap/mainwindow.py` | `closeEvent` に確認ダイアログと、後始末を待ってから閉じる処理を追加 |
| `tests/test_recording_abort.py`（新規） | 自動テスト |
| `src/synchroCap/main.py`（イテレーション2 で追加） | 終了時に、画面の部品を gc より先に片付ける。詳細は `investigation.md` |
| `tests/test_app_exit.py` | 9.1 の末尾の調整と、イテレーション2 のテスト 1 件 |

### 呼び出しの方向

`MainWindow` → `MultiViewWidget` → `RecordingController`。逆向きの通知は、既存のコールバックと Qt の Signal を使う。`MainWindow` は `RecordingController` を直接呼ばない。

### 変更しないファイル

- なし

## 3. 技術スタック

- Python 3.10、PySide6 6.8.3、imagingcontrol4（既存の環境のまま）、ffmpeg（hevc_nvenc。既存のまま）
- 新しくインストールするライブラリはない。PySide6 に付属する `shiboken6` を `main.py` で使う（イテレーション2）。打ち切りの合図には標準ライブラリの `threading.Event` を使う

## 4. 各機能の詳細設計

コード例は意図を伝えるためのもので、型ヒントと docstring は既存のコードに合わせて付ける。

### 4.1 録画の打ち切り（`RecordingController`）

#### データフロー

- 入力: `request_stop()` の呼び出し（メインスレッド）
- 中間: `self._stop_event`（`threading.Event`。初期値は未設定）
- 出力: 録画ワーカーがフレーム取得ループを抜け、既存の停止処理と後始末に進む

#### 処理ロジック

1. `__init__` に `self._stop_event = threading.Event()` を追加する
2. `prepare()` の先頭の「IDLE でなければ断る」判定の直後に `self._stop_event.clear()` を追加する（前回の打ち切りを次の録画に残さない）
3. 公開メソッドを `start()` の後に追加する

   ```python
   def request_stop(self) -> None:
       """録画の打ち切りを要求する。すぐに戻り、終わりは状態 IDLE の通知で分かる（feat-025）"""
       self._log("Stop requested")
       self._stop_event.set()
   ```

4. `_worker_mp4` と `_worker_raw` のループの条件を変える

   ```python
   # 変更前
   while time.monotonic() < end_time:
   # 変更後
   while time.monotonic() < end_time and not self._stop_event.is_set():
   ```

5. 録画の後始末では、打ち切りの有無によらず、ffmpeg が終わるまで待つ（`docs/requirements.md` 5.4 の手順 6 のとおり）。録画の準備に失敗したときの後始末だけは、今までと同じく 10 秒で待つのをやめる（メインスレッドで動き、画面が固まるため。保存する映像もない）

   - クラスの定数に `FFMPEG_WAIT_TIMEOUT_S = 10` を追加する
   - `_cleanup(self)` を `_cleanup(self, wait_until_saved: bool = True)` に変える。`_monitor_completion()` の呼び出しは変えない
   - `_abort_prepare()` の呼び出しを `self._cleanup(wait_until_saved=False)` に変える
   - `_cleanup()` の待つ部分を変える

     ```python
     # 変更前
     try:
         slot.ffmpeg_proc.wait(timeout=10)
     except Exception:
         pass
     # 変更後
     self._wait_ffmpeg(slot, wait_until_saved)
     ```

   - `_cleanup()` の後に追加する

     ```python
     def _wait_ffmpeg(self, slot: RecordingSlot, wait_until_saved: bool) -> None:
         """ffmpeg の終了を待つ。wait_until_saved が True なら、終わるまで待ち続ける（feat-025）"""
         while True:
             try:
                 code = slot.ffmpeg_proc.wait(timeout=self.FFMPEG_WAIT_TIMEOUT_S)
             except subprocess.TimeoutExpired:
                 self._log(f"[{slot.serial}] Warning: ffmpeg is still running")
                 if wait_until_saved:
                     continue
                 return
             if code != 0:
                 self._log(f"[{slot.serial}] Warning: ffmpeg exited with code {code}")
             return
     ```

6. Raw のファイルを閉じる処理の失敗を警告に出す。今は 2 か所とも `except Exception: pass` で、失敗が分からない

   - `_worker_raw()` のループの後の「停止処理: Rawファイルクローズ」と、`_cleanup()` の「Raw: 安全策」の 2 か所で、`except Exception:` と `pass` を次に変える

     ```python
     except Exception as e:
         self._log(f"[{serial}] Warning: failed to close raw file: {e}")
     ```

     `_cleanup()` では `serial` の代わりに `slot.serial` を使う

ループを抜けた後の処理は、5・6 のほかは、予定どおり終わったときと同じ既存の処理を通る。

1. ワーカー: MP4 は ffmpeg への書き込みを flush、Raw はファイルを閉じる。続けて `acquisition_stop()`、`stream_stop()`
2. `_monitor_completion()`: 全ワーカーの終了を待つ → 状態 `STOPPING` → `_cleanup()`（CSV の残りを書いて閉じる、ffmpeg の stdin を閉じて終了を待つ）→ 状態 `IDLE`

ループは 1 フレームの処理を終えてから条件を見るので、受け取ったフレームの MP4・Raw への書き込みと CSV の記録は必ず対になる。

#### 境界条件

| 場合 | 振る舞い |
|---|---|
| 開始待ちの間（フレーム 0 件） | フレームがないときは 1 ms ごとにループの条件を見るので、すぐに抜ける。MP4 は 0 フレームのファイル（実測 257 バイト、ffmpeg の終了コード 0）、Raw はファイルなし、CSV は見出しだけになる |
| ワーカーが `acquisition_start()` の前 | 既存のとおり `acquisition_start()` を呼んだ後、ループに入らずに停止処理へ進む |
| 録画は予定どおり終わり、後始末で ffmpeg を待っている間に呼ばれる | 変化なし。もともと全カメラの ffmpeg が終わるまで待っている |
| 後始末も終わった後に呼ばれる | 合図が設定されるだけで何も起きない。次の `prepare()` で消える |
| 2 回以上呼ばれる | 2 回目以降は変化なし |

#### エラーハンドリング

| エラー | 検出方法 | 動作 | ログ |
|---|---|---|---|
| ffmpeg が書き込みを受け取らない | なし（ワーカーの `write()` が戻らない） | ワーカーが終わらないので `IDLE` が通知されず、ウィンドウは閉じない | なし。Status は `Stopping...` のまま |
| stdin を閉じても ffmpeg が終わらない | `wait()` の `TimeoutExpired` | 待ち続ける。`IDLE` は通知されず、ウィンドウは閉じない。打ち切りでない録画でも同じで、終わるまで次の録画を始められない（Status は `Finalizing...`） | 10 秒ごとに `Warning: ffmpeg is still running` |
| ffmpeg が 0 以外で終わった | `wait()` の戻り値 | 後始末を続け、`IDLE` を通知する。アプリは終了する | `Warning: ffmpeg exited with code N` |
| Raw の書き込みの失敗（容量不足、書き込み禁止） | 既存の `except OSError` | 既存のとおり、そのカメラのワーカーだけループを抜ける。後始末を続け、`IDLE` を通知する。アプリは終了する | 既存の `Write error: ...` |
| Raw を閉じる処理の失敗 | `except Exception` | 後始末を続け、`IDLE` を通知する。アプリは終了する | `Warning: failed to close raw file: ...`（6 で追加） |
| CSV の書き込み・閉じる処理の失敗 | 既存の `except Exception` | 同上 | 既存の `Warning: CSV write error: ...`、`Warning: CSV close error: ...` |
| ストリームの停止の失敗 | 既存の例外処理 | 既存のとおり続ける | 既存のとおり |

強制終了は作らない（要求 4 節）。録画の準備の失敗の後始末（`_abort_prepare()`）は、1 台あたり最大 10 秒で待つのをやめる。

### 4.2 録画中かどうかの管理と通知（`MultiViewWidget`）

#### 録画中かどうかの判定

メインスレッドだけで読み書きする `self._recording_active: bool`（初期値 False）を `__init__` に追加する。

| 変更する時点 | 値 |
|---|---|
| `_on_start_recording()` で `prepare()` が成功した後、`start()` を呼ぶ直前 | True |
| `_on_recording_finished()` の先頭 | False |

`RecordingController` の状態は使わない。録画の監視スレッドが状態を `IDLE` にしてから、画面側がその通知を処理するまでに時間差がある。その間に閉じると、閉じた後に通知が処理されてカメラの映像が再開し、bug-016 と同じ異常終了になるためである。既存の `self._recording` も使わない。Simulate Recording でも True になるためである。

#### 追加する Signal とメソッド

```python
recording_finished = Signal()

def is_recording_active(self) -> bool:
    return self._recording_active

def request_recording_stop(self) -> None:
    """録画を打ち切り、終わってもプレビューを再開しない（アプリの終了用）"""
    self._skip_preview_resume = True
    self._recording_controller.request_stop()
    self.rec_status_label.setText("Stopping...")
```

`self._skip_preview_resume: bool`（初期値 False）も `__init__` に追加する。

#### `_on_recording_finished()` の変更後

```python
def _on_recording_finished(self) -> None:
    self._recording_active = False
    self._recording = False
    self.tabs_lock_changed.emit(False)
    self._set_recording_ui_enabled(not self._skip_preview_resume)

    # プレビュー再開（アプリを終了するときは再開しない）
    if not self._skip_preview_resume:
        self.resume_selected()
    self.recording_finished.emit()
```

- `_skip_preview_resume` を False に戻す処理は作らない。True にするのはアプリを終了するときだけで、その後に取り消す操作がないため
- 録画の準備に失敗したときも `_on_recording_finished()` が呼ばれて `recording_finished` が出るが、`MainWindow` 側は終了待ちのときだけ反応する（4.3）

### 4.3 閉じる操作（`MainWindow`）

#### 処理ロジック

1. `__init__` で、`self.createUI()` の直後（`self._tabs_locked = False` の隣）に `self._close_after_recording = False` を追加する
2. `createUI()` の `tabs_lock_changed.connect(...)` の次の行に `self.multi_view_widget.recording_finished.connect(self._on_recording_finished)` を追加する
3. `closeEvent` の先頭に判定を追加する。それ以降の既存の行は変えない

   ```python
   def closeEvent(self, ev: QCloseEvent):
       if self.multi_view_widget.is_recording_active():
           # 後始末の間は何もしない。終わると _on_recording_finished が閉じる
           if self._close_after_recording or not self._confirm_stop_recording():
               ev.ignore()
               return
           # 確認の間に録画が終わっていれば、そのまま閉じる
           if self.multi_view_widget.is_recording_active():
               self._close_after_recording = True
               self.multi_view_widget.request_recording_stop()
               ev.ignore()
               return
       self.multi_view_widget.stop_all()
       # 以下、既存のまま
   ```

4. メソッドを `closeEvent` の後に追加する

   ```python
   def _confirm_stop_recording(self) -> bool:
       answer = QMessageBox.question(
           self,
           "Recording in progress",
           "Recording is in progress. Stop recording and exit?\n"
           "Frames recorded so far will be saved.",
           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
           QMessageBox.StandardButton.No,
       )
       return answer == QMessageBox.StandardButton.Yes

   def _on_recording_finished(self) -> None:
       if self._close_after_recording:
           QTimer.singleShot(0, self.close)
   ```

- `QMessageBox.question` の表示中も Qt のイベント処理は続くので、録画の状態の通知は届く。ダイアログはウィンドウに対してモーダルなので、表示中に 2 つ目のダイアログは出ない
- `self.close()` を `QTimer.singleShot(0, ...)` で呼ぶのは、通知を処理し終えてから閉じるため
- Esc キーとダイアログの × ボタンは、Qt が No として返す（Yes と No だけのダイアログでは No が取り消しのボタンになる）

#### エラーハンドリング

- 録画の準備の間（`prepare()` の実行中）は、メインスレッドがふさがっていて閉じる操作は処理されない。準備が終わってから処理され、成功していれば録画中、失敗していれば録画中でないとして扱う

## 5. 状態遷移

`MainWindow` から見た状態。

| 状態 | `is_recording_active()` | `_close_after_recording` |
|---|---|---|
| A. 録画中でない | False | False |
| B. 録画中 | True | False |
| C. 後始末中（終了待ち） | True | True |
| D. 後始末の完了 | False | True |

| 今の状態 | きっかけ | 次の状態・動作 |
|---|---|---|
| A | 閉じる操作 | 終了する（bug-016 の手順） |
| B | 閉じる操作 → No | B のまま。ダイアログの間に録画が終わっていれば A で、ウィンドウは開いたまま |
| B | 閉じる操作 → Yes（まだ録画中） | C。打ち切りを要求する |
| B | 閉じる操作 → Yes（ダイアログの間に録画が終わった） | A として終了する |
| B | 録画が予定どおり終わる | A。プレビューを再開する |
| C | 閉じる操作 | C のまま。何もしない |
| C | `recording_finished` | D。プレビューを再開せず、`close()` を呼ぶ |
| D | `close()` | 終了する（bug-016 の手順） |

録画関連の操作部品は B・C・D で無効。Status の表示は、C に入ると `Stopping...`、録画スレッドが終わると既存の `Finalizing...`、その後 `Recording complete` になる。

## 6. ファイル・ディレクトリ設計

出力の場所・名前・形式は変えない。設定ファイルの変更もない。

## 7. インターフェース定義

| クラス | 追加 | 呼び出し元 |
|---|---|---|
| `RecordingController` | `request_stop(self) -> None` | `MultiViewWidget` |
| `MultiViewWidget` | `recording_finished = Signal()` | `MainWindow` が接続 |
| `MultiViewWidget` | `is_recording_active(self) -> bool` | `MainWindow` |
| `MultiViewWidget` | `request_recording_stop(self) -> None` | `MainWindow` |
| `MainWindow` | `_confirm_stop_recording(self) -> bool`、`_on_recording_finished(self) -> None` | 内部 |

## 8. ログ・デバッグ設計

- `request_stop()` で `[RecordingController] Stop requested` を出す（既存の `_log()` を使う）
- 打ち切った録画でも既存の Recording Report を出す。`expected` は予定の長さから計算するので、`delta` は負になる

## 9. テスト

### 9.1 自動テスト（カメラ不要。`tests/test_recording_abort.py`）

偽の Grabber・Sink を使い、出力は一時フォルダにする。ffmpeg は起動しない。

| # | 内容 | 期待値 |
|---|---|---|
| 1 | フレームを出し続ける偽の Sink で Raw の録画（Duration 60 秒）を始め、20 フレーム以上書いた後に `request_stop()` を呼ぶ | 5 秒以内に状態が `IDLE`。Raw のフレーム数と CSV の行数（見出しを除く）が等しく、最後のフレームまで読める |
| 2 | MP4 で同じことをする（ffmpeg の代わりに、書き込まれたバイト数を数える偽のプロセス） | 5 秒以内に状態が `IDLE`。書き込まれたバイト数 ÷ 1 フレームのバイト数が、CSV の行数と等しい。stdin が閉じられている |
| 3 | フレームを出さない偽の Sink で録画（Start after 60 秒）を始め、`request_stop()` を呼ぶ | 5 秒以内に状態が `IDLE`。CSV は見出しだけ |
| 4 | 打ち切りの後、`wait()` が `TimeoutExpired` を 3 回出してから 0 を返す偽の ffmpeg（`FFMPEG_WAIT_TIMEOUT_S` は 0.01 に短縮） | `IDLE` の通知が、`wait()` が 0 を返した後に出る。`wait()` は 4 回呼ばれる |
| 5 | 2 台。録画は予定どおり終わり、1 台目の `wait()` が `TimeoutExpired` を 1 回出した後、0 を返す。2 台目の `wait()` の中で `request_stop()` を呼ぶ | `IDLE` の通知が、2 台とも `wait()` が 0 を返した後に出る |
| 6 | `_cleanup(wait_until_saved=False)` を、`wait()` が毎回 `TimeoutExpired` を出す偽の ffmpeg で呼ぶ | `wait()` は 1 回だけ呼ばれ、`_cleanup()` が戻る |
| 7 | `prepare()` を失敗させる | `_cleanup` が `wait_until_saved=False` で呼ばれる |
| 8 | 打ち切りの後、`wait()` が 1 を返す偽の ffmpeg | `ffmpeg exited with code 1` がログに出て、`IDLE` が通知される |
| 9 | Raw の録画を 2 台で行い、1 台の Raw ファイルを、`flush()` が `OSError` を出す偽物にして `request_stop()` を呼ぶ | `failed to close raw file` がログに出て、`IDLE` が通知される。もう 1 台の Raw のフレーム数と CSV の行数は等しい |
| 10 | 同じく、1 台の CSV ファイルの `flush()` が `OSError` を出す | `CSV close error` がログに出て、`IDLE` が通知される。もう 1 台は正常 |
| 11 | `request_stop()` の後に `prepare()` を呼ぶ | 打ち切りの合図が消えている |
| 12 | 偽の部品を持つ `self` で `closeEvent` を呼ぶ。録画中で、ダイアログは No | `ignore()` が呼ばれ、打ち切りも `stop_all` も呼ばれない |
| 13 | 同じく、ダイアログは Yes | `ignore()` が呼ばれ、打ち切りが 1 回要求され、`stop_all` は呼ばれない |
| 14 | 13 の後にもう一度 `closeEvent` を呼ぶ | ダイアログが出ない。`ignore()` が呼ばれ、打ち切りは増えない |
| 15 | Yes を選ぶ間に録画が終わる（`is_recording_active` が True の次に False を返す） | `ignore()` も打ち切りも呼ばれず、`stop_all` が 1 回呼ばれる |
| 16 | 別プロセスで本物の `MainWindow` を使い（`QT_QPA_PLATFORM=offscreen`、登録カメラなし）、`_recording_active` を True にして閉じる。ダイアログは Yes を返し、`RecordingController.request_stop` は別スレッドで 0.2 秒後に状態 `IDLE` を通知する偽物 | 終了コード 0 でプロセスが終わる。`resume_selected` が呼ばれない。出力に `Traceback` と `Library.init was not called` がない |

既存の `tests/test_app_exit.py` のテスト 1・2 は、`is_recording_active()` が False を返すように偽の部品を設定する（`MagicMock` の戻り値は真と扱われるため）。ほかは変えない。既存のテストも全件実行し、結果を `tests/results/feat-025_test_result.txt` に保存する。

### 9.2 カメラを使う確認（Claude Code が実行）

`experiments/close_while_recording.py` で、8 台を実際に録画しながら閉じる。画面は出さず、出力は一時フォルダに置いて、確認の後に消す。アプリの通常の録画と同じ手順なので、カメラのトリガーの設定は通常の録画と同じように変わる。

| 条件 | 設定 | 合格 |
|---|---|---|
| mp4 mid | Start after 2 秒、Duration 20 秒、開始から 3 秒ほど録画した時点で Yes | 下の共通条件。フレーム数が 1 以上、予定（600）未満 |
| raw mid | 同上（Raw） | 同上 |
| mp4 wait | Start after 30 秒、2 秒後に Yes | 下の共通条件のうちファイルの読み取り以外。フレーム数 0 |
| mp4 cancel | Start after 2 秒、Duration 5 秒、録画中に No、終わった後に閉じる | 下の共通条件。フレーム数が 150 以上 |

共通条件: 終了コード 0、`Traceback` と `Library.init was not called` が 0 件、Yes から終了まで 10 秒以内、8 台とも MP4・Raw のフレーム数が CSV の行数と一致。各条件を 2 回、計 8 回実行する。

### 9.3 本物の画面での確認（ユーザーが実行）

1. MP4、Duration 30 秒で録画し、録画開始から約 10 秒後に × → No → 録画が続き、最後まで終わる。映像が戻ってから、もう一度 × で閉じる。確認は出ずに閉じ、エラーが出ない
2. 同じ設定で、録画開始から約 10 秒後に × → Yes → 自動で閉じる。エラーが出ず、8 台の MP4 が再生できる
3. Start after 10 秒の待ち時間の間に × → Yes → 自動で閉じる。エラーが出ない

## 10. 設計判断

| 判断 | 採用 | 却下した案と理由 |
|---|---|---|
| 後始末の待ち方 | 閉じる操作をいったん取り消し、終わりの通知で閉じる | `closeEvent` の中で録画スレッドの終了を待つ: その間画面が固まり、OS が「応答なし」と表示する |
| ffmpeg の待ち方 | 録画の後始末では、いつも終わるまで待つ | 打ち切りのときだけ待つ: 後始末の途中で Yes が選ばれると、先に時間切れになったカメラの保存を確認できない。要求を受けてから確認し直す案も、確認の後から `IDLE` の通知までに Yes が選ばれると漏れる |
| 打ち切りの伝え方 | `threading.Event` をワーカーが見る | メインスレッドから `stream_stop()` を呼ぶ: ワーカーが使っている途中の部品を止めることになり、`docs/requirements.md` 5.5 に反する |
| 確認のボタン | 最初の選択は No | Yes: Enter キーの押し間違いで録画を失う |
| ダイアログの言語 | 英語 | 日本語: Tab3 の既存のメッセージがすべて英語のため、合わせる |
| 書き込みに失敗したとき | ターミナルに警告を出して終了する | ダイアログで知らせてから終了する: 閉じる操作をしない録画でもターミナルの警告だけであり、知らせ方を変えるなら両方をそろえて別案件で扱う |
| 映像のないファイル | 残す | 自動で削除する: 誤って必要なファイルを消すおそれがある |
| 画面の部品の片付け（イテレーション2） | gc の前に `shiboken6.delete(w)` を呼ぶ | `investigation.md` 3.4 を参照 |
