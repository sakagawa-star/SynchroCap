# bug-016 調査・修正計画

## イテレーション1 (2027-01-01)

### 1. 不具合の特定

- **対応する要求ID**: 既存の要求にはない（`docs/requirements.md` と各案件の `requirements.md` を確認した）。本修正で `docs/requirements.md` に 5.6 を追加する（3.4 節）
- **対応する設計セクション**: 既存の設計にはない。本修正で `docs/feature_design.md` に 11.4 を追加する（3.4 節）
- **案件の種別**: `docs/BUGFIX_STANDARD.md` は、要求に記述がない不具合を feat として扱うと定めている。本件は、今ある終了の操作が異常終了するという明らかな不具合なので、**ユーザーの決定（2027-01-01）により例外として bug のまま進め**、不足していた要求と設計を本案件で追加する
- **現在の動作**: カメラの映像が出ている状態でウィンドウを閉じると、`RuntimeError: Library.init was not called` が表示され、SIGABRT または SIGSEGV で異常終了する
- **期待する動作**（追加する要求 5.6）: 録画していないときにウィンドウを閉じると、エラーを表示せず終了コード 0 で終わる
- **再現手順**: README.md の「再現手順」。カメラがあれば `experiments/close_repro.py` でも再現できる
- **エラーメッセージ**（Tab3 に 8 台を映して閉じたとき。同じ内容が台数・フレームの分だけ繰り返される）:

```
Exception ignored on calling ctypes callback function: <function QueueSink.__init__.<locals>.frames_queued_fn at 0x752081118e50>
Traceback (most recent call last):
  File ".../site-packages/imagingcontrol4/queuesink.py", line 150, in frames_queued_fn
    listener.frames_queued(self)
  File "/home/digital-twin/git/SynchroCap/src/synchroCap/ui_multi_view.py", line 44, in frames_queued
    sink.pop_output_buffer()
  File ".../site-packages/imagingcontrol4/queuesink.py", line 249, in pop_output_buffer
    if not Library.core.ic4_queuesink_pop_output_buffer(self._handle, ctypes.pointer(h)):
  File ".../site-packages/imagingcontrol4/library.py", line 20, in core
    raise RuntimeError("Library.init was not called")
RuntimeError: Library.init was not called
```

### 2. 原因分析

原因は 2 つあり、両方を直さないと症状は消えない。どちらも根本原因である。

#### 2.1 映像を止めずにライブラリを閉じている（異常終了の原因）

`MainWindow.closeEvent`（`src/synchroCap/mainwindow.py:304`）が止めるのは、次の 2 つだけである。

| 映像 | 使う部品 | 閉じるときに止めているか |
|---|---|---|
| Tab5（Calibration） | `calibration_widget._grabber` | 止めている |
| Device メニューで開いたカメラ | `MainWindow.grabber` | 止めている |
| Tab3（Multi View）の最大 8 台 | `multi_view_widget.slots[i]["grabber"]` | **止めていない** |
| Tab2（Camera Settings） | `camera_settings_widget.preview_grabber` | **止めていない** |

Tab2 の映像は、`CameraSettingsWidget.__init__` が `refresh_channels()` を呼ぶため、**アプリの起動時に始まる**。Tab3・Tab4・Tab5 に切り替えると止まる。したがって、起動してタブを切り替えずに（Tab1 のまま）閉じても異常終了する。

映像が届き続けたまま `main.py` の `with` を抜けて `Library.exit()` が呼ばれ、届いた映像の処理が閉じた後のライブラリを呼ぶ。異常終了は IC4 の内部（`libic4core.so`）で起きる。内部のどの処理が `abort` を呼ぶかは未特定だが、映像を止めると異常終了しなくなることは 2.3 節で確かめた。

#### 2.2 部品が残ったままライブラリを閉じている（エラー表示の原因）

`main()`（`src/synchroCap/main.py`）では、変数 `w`（MainWindow）が `with` を抜けた後も残る。`w` の持つ `Grabber`・`Sink`・`Display` は `Library.exit()` の後に片付けられ、`__del__` が閉じた後のライブラリを呼んで例外になる。

#### 2.3 確認した結果

`experiments/close_repro.py` を使い、`src/` を変えずに確かめた（2027-01-01、カメラ 8 台を接続）。下表の none・stop は各 1 回、plan は 3 節の修正と同じ形で各 2 回（計 10 回）実行した結果で、plan は 2 回とも同じだった。「エラー」は `RuntimeError: Library.init was not called` の件数。

| 状態 | 今のコード（none） | 止めるだけ（stop） | 止めて解放（plan） |
|---|---|---|---|
| Tab3 に 8 台 | SIGABRT、エラー 25 | 終了コード 0、エラー 31 | 終了コード 0、エラー 0 |
| Tab1 のまま（Tab2 の映像が裏で動作） | SIGABRT、エラー 0 | 終了コード 0、エラー 31 | 終了コード 0、エラー 0 |
| Tab2 | 未実施 | 未実施 | 終了コード 0、エラー 0 |
| Tab5 | 未実施 | 未実施 | 終了コード 0、エラー 0 |
| Device メニューで 1 台 | 未実施 | 未実施 | 終了コード 0、エラー 0 |

このスクリプトを整える前の試行では、今のコードの Tab2 は 2 回のうち 1 回が SIGABRT、1 回は終了コード 0 でエラーだけ、Tab5 は 1 回でエラーだけ（39 件）、Device メニューは 1 回で SIGABRT だった。

**この確認の限界**: 画面を出さずに実行するため、IC4 の表示用ウィンドウを普通の QWidget に置き換えている。本物の表示部品（OpenGL）を含む終了は、実機確認（5.2 節）で確かめる。

### 3. 修正内容

#### 3.1 `src/synchroCap/mainwindow.py` の `closeEvent`

修正前:

```python
    def closeEvent(self, ev: QCloseEvent):
        if self.calibration_widget is not None:
            self.calibration_widget.stop_live_view()
```

修正後（2 行を追加。以降の行は変えない）:

```python
    def closeEvent(self, ev: QCloseEvent):
        self.multi_view_widget.stop_all()
        self.camera_settings_widget.stop_preview_only()
        if self.calibration_widget is not None:
            self.calibration_widget.stop_live_view()
```

どちらも、タブを切り替えるときに使っている既存の処理である。映像が出ていない状態で呼んでも何もしない。

#### 3.2 `src/synchroCap/main.py`

`import gc` を追加し、`main()` の `app.exec()` の後に 2 行（とコメント）を追加する。修正後の全文:

```python

import gc

import imagingcontrol4 as ic4

from PySide6.QtWidgets import QApplication

from mainwindow import MainWindow

def main():
    with ic4.Library.init_context():
        app = QApplication()
        app.setApplicationName("synchroCap")
        app.setApplicationDisplayName("SynchroCap")
        app.setStyle("fusion")

        w = MainWindow()
        w.show()

        app.exec()

        # IC4 の部品（Grabber など）を、ライブラリが閉じる前に解放する（bug-016）
        del w
        gc.collect()

if __name__ == "__main__":
    main()
```

- 必要な保証は「`MainWindow` と IC4 の部品が、`Library.exit()` より先に解放されること」である
- `gc.collect()` が要るのは、`MainWindow` が循環参照（自分を参照する lambda など）を持ち、`del w` だけでは片付かないため
- `QApplication` は今と同じく `Library.exit()` の時点でも残っている（PySide6 6.8.3 で確認）。IC4 の部品を持たないので、先に破棄する必要はない

#### 3.3 変更しないもの

| 対象 | 理由 |
|---|---|
| `ui_multi_view.py`、`ui_camera_settings.py`、`ui_calibration.py` | 既存の停止の処理をそのまま使う |
| `recording_controller.py` | 録画中の終了は feat-025 で扱う（4 節） |
| `tools/inv003_rx_ring_capture.py`、inv-003 の `ptp_wait.py` | エラーの表示だけで異常終了せず、測定結果にも影響しない。inv-003 は完了しており、測定に使ったときのまま残す |

エラーの表示だけを隠す方法はとらない。本当のエラーまで隠れるためである。

#### 3.4 要求仕様書・機能設計書への追加

どちらも、実機確認の合格後の完了処理で Claude Code 本体が行う。

`docs/requirements.md` の 5.5 の後に追加:

> ### 5.6 アプリの終了（bug-016）
> - 録画していないときにウィンドウを閉じると、カメラの映像が出ているかどうかとどのタブを開いているかによらず、エラーを表示せず終了コード 0 で終わること。
> - 録画中に閉じた場合の動作は feat-025 で定める。

`docs/feature_design.md` の 11.3 の後に追加:

> ### 11.4 アプリの終了手順（bug-016）
>
> 1. `MainWindow.closeEvent` で、すべてのタブと Device メニューのカメラの映像を止める
> 2. `main.py` の `main()` で、`MainWindow` と IC4 の部品を解放する（`del w` と `gc.collect()`）
> 3. IC4 のライブラリを閉じる（`Library.exit()`）。`QApplication` はこの時点で残っていてよい
>
> カメラの映像を出す部品を新しく追加するときは、1 で止める対象に加える。録画中の終了は feat-025 で定める。

### 4. 影響範囲

- **他の機能への影響**: 終了の処理だけが変わる。起動・プレビュー・録画・設定の処理は変わらない
- **終了にかかる時間**: カメラを止める分だけ延びる。`close_repro.py` では、8 台でも閉じる操作を含む全体が約 4〜5 秒で終わった
- **録画中に閉じた場合**: 本修正の対象外。今と同じく録画は途中で終わり、異常終了やエラー表示も残り得る。ユーザーの決定（2027-01-01）により「確認のうえ、そこまでの映像を保存して閉じる」機能を feat-025 で作る。それまでは録画中に閉じない運用とする
- **リグレッションリスク**: 本物の表示部品を片付ける順番が変わる。実機確認で確かめる

### 5. 確認方法

#### 5.1 自動テスト（カメラ不要。`tests/test_app_exit.py` を新規作成）

| # | 内容 | 期待値 |
|---|---|---|
| 1 | 偽の部品を持つオブジェクトを `self` として `MainWindow.closeEvent` を呼ぶ | `stop_all`・`stop_preview_only`・`stop_live_view` が各 1 回呼ばれる |
| 2 | 1 と同じ。ただし `calibration_widget` が `None` | 例外が出ず、`stop_all`・`stop_preview_only` が各 1 回呼ばれる |
| 3 | 別プロセスで、本物の Qt（`QT_QPA_PLATFORM=offscreen`）を使って `main.main()` を呼ぶ。`main.ic4.Library.init_context` は終了の時点を記録する偽物に、`main.MainWindow` は循環参照を持ち、表示後すぐ閉じる `QMainWindow` の派生クラスに替える | 終了コード 0。MainWindow の解放が `init_context` の終了より先に記録される |

テスト 3 は、修正前の `main.py` では失敗することを確かめてある（解放が記録されないまま `init_context` が終わる）。

既存のテストも全件実行し、結果を `tests/results/bug-016_test_result.txt` に保存する。

#### 5.2 手動・実機での確認

1. **カメラを使う確認（Claude Code が実行）**: 実装後に `close_repro.py` を MODE `none`（`src/` のコードのまま）で、tab1・tab2・tab3・tab5・device の各 2 回実行する。合格: 10 回とも終了コード 0、`Library.init was not called` が 0 件
2. **本物の画面での確認（ユーザーが実行）**: `bash ~/bin/start_camera_aurora2.sh` で起動し、次の状態でウィンドウを閉じる。合格: どれも「中止 (コアダンプ)」と `Library.init was not called` が出ない
   - 起動してタブを切り替えずに閉じる
   - Tab2 に映して閉じる
   - Tab3 に 8 台を映して閉じる
   - Tab5 に 1 台を映して閉じる
   - Tab3 で 10 秒の録画を最後まで行い、プレビューが戻ってから閉じる

## イテレーション2 (2027-01-01)

### 1. 不具合の特定

- **経緯**: イテレーション1の修正（3 節）を実装し、5.1 節の自動テストと 5.2 節の 1（カメラを使う確認）は合格した。5.2 節の 2（本物の画面での確認）の 1 回目「起動してタブを切り替えずに閉じる」で、別のエラーが 3 件表示され不合格となった。2 回目以降は行っていない
- **対応する要求ID**: `docs/requirements.md` 5.6「エラーを表示せず終了コード 0 で終わる」
- **対応する設計セクション**: `docs/feature_design.md` 11.4
- **現在の動作**: 異常終了と `Library.init was not called` は出なくなったが、次の表示が 3 件出る
- **期待する動作**: 何もエラーを表示しない
- **エラーメッセージ**（同じ内容が 3 回）:

```
Error calling Python override of QWidget::eventFilter(): Traceback (most recent call last):
  File ".../site-packages/imagingcontrol4/pyside6/display.py", line 117, in eventFilter
    if object != self._display_window:
AttributeError: 'DisplayWidget' object has no attribute '_display_window'
```

### 2. 原因分析

- **原因箇所**: `MainWindow.createUI`（`src/synchroCap/mainwindow.py:181`）の `self.video_widget = ic4.pyside6.DisplayWidget()`
- **原因の説明**: `video_widget` は Device メニューのカメラ用の表示部品で、作った直後に隠され、どのレイアウトにも入らない。そのため**親ウィンドウがない**。ほかの表示部品（Tab2 の 1 個、Tab3 の 8 個）はレイアウトに入るので、`MainWindow` の子になっている
  - 子の表示部品は、`MainWindow` が片付くときに Qt が一緒に片付ける
  - 親のない `video_widget` は、イテレーション1で追加した `gc.collect()` が片付ける。このとき Python 側の属性（`_display_window`）が先に消え、その後に Qt 側の片付けのイベントが `eventFilter` に届くため、属性が見つからず例外になる
- **根本原因か**: 根本原因である。`MainWindow` の部品でありながら、親子関係が設定されていない
- **イテレーション1で見つからなかった理由**: `close_repro.py` は `DisplayWidget` を普通の QWidget に置き換えており、`eventFilter` が動かなかった
- **確認した結果**: 本物の `DisplayWidget` を使い、OpenGL の描画だけを外した `experiments/close_repro_display.py` で確かめた（2027-01-01、カメラ 8 台を接続）

| 条件 | 終了コード | `_display_window` のエラー | ほかのエラー |
|---|---|---|---|
| 今のコード（none）: tab1、tab3 を各 1 回 | 0 | 各 3 件 | 0 件 |
| 修正（parent）: tab1・tab2・tab3・tab5・device を各 2 回 | 10 回とも 0 | 0 件 | 0 件 |

### 3. 修正内容

#### 3.1 `src/synchroCap/mainwindow.py` の `createUI`

修正前:

```python
        self.video_widget = ic4.pyside6.DisplayWidget()
        self.video_widget.setMinimumSize(640, 480)
        self.video_widget.hide()
```

修正後（1 行を追加）:

```python
        self.video_widget = ic4.pyside6.DisplayWidget()
        self.video_widget.setParent(self)
        self.video_widget.setMinimumSize(640, 480)
        self.video_widget.hide()
```

`DisplayWidget` のコンストラクタは親を受け取らないため、`setParent` を使う。

#### 3.2 変更しないもの

- イテレーション1の修正（`closeEvent` の 2 行、`main.py` の `del w` と `gc.collect()`）はそのまま残す。異常終了と `Library.init was not called` を防ぐために必要である
- `imagingcontrol4` の `display.py` は外部ライブラリなので変更しない

#### 3.3 要求仕様書・機能設計書への反映

イテレーション1の 3.4 節は、要求 5.6 と設計 11.4 の追加を実機確認の合格後としていたが、`docs/BUGFIX_STANDARD.md` は実装前の保存を求めている。そのため時期を改め、**イテレーション2の実装前に両方を本体の文書へ追加した**（2027-01-01）。要求 5.6 は 3.4 節の案のとおり。設計 11.4 は、3.4 節の案の最後の段落を次に差し替えたもの。

> カメラの映像を出す部品を新しく追加するときは、1 で止める対象に加える。表示部品（`DisplayWidget`）は、レイアウトに入れるか `setParent` で、必ず `MainWindow` の子にする。録画中の終了は feat-025 で定める。

### 4. 影響範囲

- **他の機能への影響**: `video_widget` は今も隠れたままで、コードに表示する処理はない（`mainwindow.py` の 4 行だけで使用）。見た目は変わらない
- **リグレッションリスク**: Device メニューのカメラの映像の受信。`close_repro_display.py` の device で、受信中になることを確かめた

### 5. 確認方法

#### 5.1 自動テスト（`tests/test_app_exit.py` に 1 件追加）

| # | 内容 | 期待値 |
|---|---|---|
| 4 | 別プロセスで `QT_QPA_PLATFORM=offscreen`、`XDG_DATA_HOME` を空の一時フォルダにして、本物の `MainWindow` と IC4 のライブラリで `main.main()` を呼び、表示の 0.5 秒後に閉じる。`_DisplayWindow._lazy_initialize` と `_render_now` は何もしない関数に替える（OpenGL を使わないため）。登録カメラがないので、カメラは開かない | 終了コード 0。標準出力・標準エラーに `Traceback`・`Error calling Python override`・`Library.init was not called` が含まれない |

テスト 4 は、修正前の `mainwindow.py` では失敗することを確かめる。既存のテストも全件実行し、結果を `tests/results/bug-016_test_result.txt` に上書き保存する。

#### 5.2 手動・実機での確認

1. **カメラを使う確認（Claude Code が実行）**: 実装後に `close_repro_display.py` を MODE `none`（`src/` のコードのまま）で、tab1・tab2・tab3・tab5・device の各 2 回実行する。合格: 10 回とも終了コード 0 で、出力に `Traceback` と `Library.init was not called` が 0 件
2. **本物の画面での確認（ユーザーが実行）**: イテレーション1の 5.2 節の 2 と同じ 5 つの状態で、1 回目からやり直す。合格: どれも `中止 (コアダンプ)`・`Traceback`・`Library.init was not called` が出ない

### 6. 確認の結果 (2027-01-01)

- **自動テスト**: 296 passed, 1 skipped（`tests/results/bug-016_test_result.txt`）。テスト 4 は、追加した 1 行を除いた `mainwindow.py` では失敗する
- **カメラを使う確認（5.2 節の 1）**: 10 回とも合格
- **本物の画面での確認（5.2 節の 2）**: ユーザーが実施し、5 つの状態すべて合格。新しいコアダンプの記録もない

| 回 | 状態 | 起動時刻 | 結果 |
|---|---|---|---|
| 1 | タブを切り替えない | 19:27 | 合格 |
| 2 | Tab2 | 19:29 | 合格 |
| 3 | Tab3 に 8 台 | 19:30 | 合格 |
| 4 | Tab5 に 1 台 | 19:31 | 合格 |
| 5 | Tab3 で 10 秒の録画（MP4、8 台とも 306 フレーム）の後 | 19:32 | 合格 |
