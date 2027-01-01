# bug-017 調査・修正計画

## イテレーション1 (2027-01-01)

### 1. 不具合の特定

- **対応する要求ID**: `docs/requirements.md` 4.2「Start によりスケジュール確定・録画開始」
- **対応する設計セクション**: `docs/feature_design.md` 9.1（録画開始前のエラー）
- **現在の動作**: 録画の開始に一度失敗すると、原因が解消した後も Start のたびに「Recording is already in progress」で失敗する。アプリを再起動するまで録画できない
- **期待する動作**: 9.1「PTP Slave待機タイムアウト（30秒）: **全体中止**、エラーメッセージ表示、**IDLE状態に戻る**」。ffmpeg 起動失敗も同じ。次の Start で録画を始められる
- **再現手順**: `experiments/retry_repro.py none`（カメラが必要。録画はせず、カメラの設定も変えない）。アプリの画面での手順は 5.2 節
- **エラーメッセージ**（例外ではないのでトレースバックはない。カメラ 8 台で `retry_repro.py none` を実行）:

```
[RecordingController] State: error - PTP synchronization failed. Slave: 0, Master: 8, Other: 0
DIALOG: Failed to start recording: PTP synchronization failed. Slave: 0, Master: 8, Other: 0
AFTER 1: state=error start_enabled=True label=Ready streaming=8
[RecordingController] State: error - Recording is already in progress
DIALOG: Failed to start recording: Recording is already in progress
AFTER 2: state=error start_enabled=True label=Ready streaming=8
```

### 2. 原因分析

- **原因箇所**: `src/synchroCap/recording_controller.py` の `RecordingController.prepare()`
- **原因の説明**: 失敗すると `_set_error()` が状態を `ERROR` にする。`prepare()` は失敗のまま戻り、状態を `IDLE` に戻さない。次の `prepare()` は、先頭の `if self._state != RecordingState.IDLE:` で拒否する
- **対象の経路**: `prepare()` が失敗で戻る次の 5 か所すべて
  1. 出力フォルダの作成に失敗
  2. 使えるカメラがない
  3. PTP の同期待ちの時間切れ（`_wait_all_slaves`）
  4. カメラのパラメータ取得・スケジュール設定の失敗（`_calculate_and_schedule`）
  5. ffmpeg の起動・録画用ストリームの準備の失敗（`_setup_recording`）
- **根本原因か**: 根本原因である。設計 9.1 の「IDLE状態に戻る」が実装されていない

### 3. 修正内容

#### 3.1 `src/synchroCap/recording_controller.py`

(a) 上の 5 か所の戻り方を、新しい内部メソッド `_abort_prepare()` に置き換える。`prepare()` の先頭の「Recording is already in progress」の `return False` は変えない。

修正前（1〜5 の順）:

```python
        except OSError as e:
            self._set_error(f"Failed to create output directory: {e}")
            return False
```
```python
        if not self._slots:
            self._set_error("No valid cameras found")
            return False
```
```python
        if not self._wait_all_slaves():
            self._cleanup()
            return False
```
```python
        if not self._calculate_and_schedule():
            self._cleanup()
            return False
```
```python
        if not self._setup_recording():
            self._cleanup()
            return False
```

修正後:

```python
        except OSError as e:
            self._set_error(f"Failed to create output directory: {e}")
            return self._abort_prepare()
```
```python
        if not self._slots:
            self._set_error("No valid cameras found")
            return self._abort_prepare()
```
```python
        if not self._wait_all_slaves():
            return self._abort_prepare()
```
```python
        if not self._calculate_and_schedule():
            return self._abort_prepare()
```
```python
        if not self._setup_recording():
            return self._abort_prepare()
```

(b) `prepare()` と `start()` の間に追加する:

```python
    def _abort_prepare(self) -> bool:
        """録画準備の失敗後に後始末をし、次の録画を始められる状態に戻す（bug-017）"""
        self._cleanup()
        # 失敗は _set_error() で通知済み。IDLE を通知すると画面側が録画の完了として扱うため、通知しない
        self._state = RecordingState.IDLE
        return False
```

- `_cleanup()` はエラーメッセージを消さないので、画面側が後で読む `get_error_message()` は失敗の理由を返す
- 1・2 では `self._slots` が空なので、`_cleanup()` は何もしない

#### 3.2 採用しなかった案

- **`prepare()` の先頭で `ERROR` のときも開始を認める**: 録画中に `prepare()` が呼ばれると「Recording is already in progress」で状態が `ERROR` になる。この案では、その次の呼び出しが録画中でも通ってしまう。今は画面の Start が無効なので起きないが、二重の録画を防ぐ仕組みを弱めるため採用しない

#### 3.3 変更しないもの

- `src/synchroCap/ui_multi_view.py`: 失敗したときに画面を戻し、映像を再開する処理は今のまま正しく動く（2 節の実験で、失敗の後も 8 台の映像が出ている）
- 状態 `ERROR` は残す。失敗を画面に通知するために使う

#### 3.4 `docs/feature_design.md` の変更（実装前に反映済み。2027-01-01）

- 3.3 の状態の一覧に、実装にあって設計書にない `ERROR` を追加
- 9.1 に、表にない失敗も同じ扱いにすることと、IDLE に戻す時点を追加

### 4. 影響範囲

- **他の機能への影響**: 録画の開始に失敗したときだけ動作が変わる。成功したときの流れは変わらない
- **`tools/inv003_rx_ring_capture.py`**: `RecordingController` を使っていないため、影響しない
- **リグレッションリスク**: 失敗の直後に状態が `IDLE` になる。`get_state()`・`is_recording()` を `src/` で呼んでいる所はない

### 5. 確認方法

修正の効果は、`retry_repro.py plan`（`prepare()` の外側で同じ状態の戻し方をする）で確かめた。2 回目の開始が PTP の待機を通り、どちらの失敗の後も状態は `idle`、Start は有効、映像は 8 台だった。

#### 5.1 自動テスト（カメラ不要。`tests/test_recording_controller.py` を新規作成）

偽の Grabber を使い、出力は一時フォルダにする。

| # | 内容 | 期待値 |
|---|---|---|
| 1 | 2 節の 5 つの経路それぞれで失敗させる | `prepare()` が False。状態は `IDLE`。`get_error_message()` は失敗の理由を返す。最後に通知された状態は `ERROR` |
| 2 | PTP の時間切れで失敗した後、PTP を Slave にして `prepare()` を呼ぶ（スケジュール設定と録画の準備は成功する偽物） | `prepare()` が True。状態は `SCHEDULED` |
| 3 | 状態が `RECORDING` のときに `prepare()` を 2 回呼ぶ | 2 回とも False。エラーメッセージは「Recording is already in progress」。状態は `IDLE` にならない |

テスト 1・2 は、修正前のコードでは失敗することを確かめる。既存のテストも全件実行し、結果を `tests/results/bug-017_test_result.txt` に保存する。

#### 5.2 実機での確認

1. **Claude Code が実行**: 実装後に `retry_repro.py none`（`src/` のコードのまま）を 2 回実行する。合格: 2 回とも、2 回目の Start が `STOP HERE (PTP wait passed)` まで進み、`Recording is already in progress` が出ず、`AFTER 1`・`AFTER 2` が `state=idle start_enabled=True streaming=8`
2. **ユーザーが本物の画面で実行**: 出力フォルダを一時的に書き込み禁止にして失敗させ、戻してから録画する
   1. `chmod u-w ~/git/SynchroCap/src/synchroCap/captures`
   2. `bash ~/bin/start_camera_aurora2.sh` で起動し、Tab3 に 8 台を映す。Output Format を MP4、Duration を 10 秒にして Start を押す → 「Failed to create output directory」と表示される
   3. アプリは閉じずに、別のターミナルで `chmod u+w ~/git/SynchroCap/src/synchroCap/captures`
   4. もう一度 Start を押す → 合格: 録画が始まり、8 台分の MP4 が保存される

### 6. 確認の結果 (2027-01-01)

- **自動テスト**: 303 passed, 1 skipped（`tests/results/bug-017_test_result.txt`）。追加した 7 件のうちテスト 1・2 の 6 件は、修正前のコードでは失敗する
- **カメラを使う確認（5.2 節の 1）**: 2 回とも合格
- **本物の画面での確認（5.2 節の 2）**: ユーザーが実施し合格（20:03〜20:05）。1 回目は「Failed to create output directory」で失敗し、アプリを閉じずに行った 2 回目は録画が始まった。`src/synchroCap/captures/` に 8 台分の MP4 が保存され、どれも 306 フレームで、CSV の行数と一致した
