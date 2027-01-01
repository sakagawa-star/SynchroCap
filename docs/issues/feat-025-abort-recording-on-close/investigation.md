# feat-025: 実機確認で見つかった不具合の修正計画

## イテレーション2 (2027-01-01): 閉じたときに表示部品のエラーが出る

イテレーション1 は design.md による最初の実装を指す。

### 1. 不具合の特定

- **経緯**: design.md 9.3 の 1（録画中に No を選び、録画が終わってから閉じる）をユーザーが本物の画面で行い、閉じた後にエラーが 6 件表示された。不合格。録画は 8 台とも 905〜906 フレームで、最後まで続いた（予定 900）。9.3 の 2・3 はまだ行っていない
- **対応する要求ID**: FR-005・FR-008、`docs/requirements.md` 5.6「エラーを表示せず終了コード 0 で終わる」
- **対応する設計セクション**: `docs/feature_design.md` 11.4 の手順 2（`main.py` での解放）
- **再現手順**: アプリを起動し、`gc.collect()`（Python のメモリ整理の全体の回収）を 1 回以上はさんでからウィンドウを閉じる。録画も確認ダイアログも要らない。ユーザーの操作では、閉じるまでの約 1 分以上の間に Python が自動で全体の回収を行ったと見ている（回数は記録していない）
- **期待する動作**: 何もエラーを表示しない
- **エラーメッセージ**（同じ内容が 6 回）:

```
Error calling Python override of QWidget::eventFilter(): Traceback (most recent call last):
  File ".../site-packages/imagingcontrol4/pyside6/display.py", line 117, in eventFilter
    if object != self._display_window:
AttributeError: 'DisplayWidget' object has no attribute '_display_window'
```

### 2. 原因分析

- **原因箇所**: `main()`（`src/synchroCap/main.py`）の `del w` と `gc.collect()`
- **原因の説明**: `gc.collect()` は、参照の輪になっている部品を順番に片付ける。表示部品（`DisplayWidget`）の Python 側の属性（`_display_window`）が先に消え、その後に Qt 側の部品が片付くと、Qt のイベントが `eventFilter` に届いても属性が見つからず例外になる。どちらが先になるかは gc が持つ部品の並びで決まり、並びは、それまでに gc が動くと変わる
- **根本原因か**: 根本原因である。Qt の部品の片付けを、順番を決められない gc に任せている
- **bug-016 との関係**: 同じエラーを bug-016 のイテレーション2 で扱い、`video_widget` を `MainWindow` の子にした。その対策は、閉じるまでに gc が動いていない場合にしか効かない。`video_widget` は子になっていてもエラーを出す（下の表）。**bug-016 の修正の漏れであり、feat-025 の変更で生じたものではない**
- **これまで見つからなかった理由**: bug-016 と feat-025 の確認用スクリプトは、起動から数秒〜十数秒で閉じる。同じスクリプトの中で gc を呼ぶと、同じエラーが同じ件数出る
- **取り下げた見立て**: 最初は「確認ダイアログを出した後に閉じるのが原因」と考えたが、本物のダイアログを出して No を押しても、gc を呼ばなければエラーは出なかった（6 回）
- **確認した結果**（2027-01-01）:

| 条件 | 今のコード | 修正案 |
|---|---|---|
| カメラなし。閉じる前の gc が 0 回（Tab1 のまま、Tab3 を開く、を各 1 回） | 0 件 | 0 件 |
| カメラなし。gc が 1・2・3・4・5 回（同じく各 1 回、計 10 回） | 10 回とも 6 件（`video_widget` が 3、Tab2 の表示部品が 3） | 10 回とも 0 件 |
| カメラ 8 台。MP4 の録画中に No、終わってから閉じる。gc 3 回 | 6 件 | 0 件 |
| カメラ 8 台。MP4 の録画中に Yes。gc 3 回 | 測っていない | 0 件 |

終了コードはどの回も 0、`Library.init was not called` はどの回も 0 件。再現用スクリプトは `experiments/close_after_gc.py`。

### 3. 修正内容

#### 3.1 `src/synchroCap/main.py`

gc の前に、`MainWindow` とその子の Qt の部品をまとめて片付ける。この時点では Python 側の属性がすべて残っているので、`eventFilter` は正しく動く。

修正前:

```python
import imagingcontrol4 as ic4

from PySide6.QtWidgets import QApplication
```

```python
        # IC4 の部品（Grabber など）を、ライブラリが閉じる前に解放する（bug-016）
        del w
        gc.collect()
```

修正後:

```python
import imagingcontrol4 as ic4
import shiboken6

from PySide6.QtWidgets import QApplication
```

```python
        # 画面の部品を先にまとめて片付ける。gc に任せると、表示部品の属性が先に消えてエラーになる（feat-025）
        shiboken6.delete(w)
        # IC4 の部品（Grabber など）を、ライブラリが閉じる前に解放する（bug-016）
        del w
        gc.collect()
```

- `shiboken6` は PySide6 と一緒に入る部品（今の環境で 6.8.3）で、新しいインストールは要らない
- `shiboken6.delete(w)` は、Qt の部品をその場で片付ける。Python の変数 `w` と属性は残るので、`del w` と `gc.collect()` は今までどおり必要である

#### 3.2 変更しないもの

- `mainwindow.py` の `self.video_widget.setParent(self)`（bug-016）: 子でないと `shiboken6.delete(w)` で一緒に片付かないので、必要である
- feat-025 の変更（`recording_controller.py`、`ui_multi_view.py`、`mainwindow.py`）: 原因ではない
- `imagingcontrol4` の `display.py`: 外部ライブラリなので変更しない

#### 3.3 文書への反映（実装前に保存済み）

- `docs/feature_design.md` 11.4: 手順 2 に、画面の部品を先に片付けることを追加
- `docs/TECH_STACK.md`: `shiboken6` の行を追加
- `design.md`: 2 節の「変更しないファイル」、3 節、10 節を、この計画に合わせて変更
- `requirements.md` 5 節: 使うライブラリに、PySide6 に付属する shiboken6 を明記（動作の要求は変えない）

#### 3.4 却下した案

| 案 | 理由 |
|---|---|
| 閉じるときに全表示部品の `removeEventFilter` を呼ぶ | `DisplayWidget` の内部の変数を外から使うことになる。表示部品を追加するたびに対応が必要で、漏れると再発する |
| `gc.collect()` をやめる | bug-016 の異常終了が再発する |
| `w.deleteLater()` を使う | イベントの処理を続けて 1 回呼ぶ必要があり、手順が増える。効果は同じ |

### 4. 影響範囲

- **他の機能への影響**: アプリの終了時だけ。起動中の動作は変わらない
- **リグレッションリスク**: 終了時の異常終了（bug-016）。5 節の確認で、全タブと録画の後を確かめる

### 5. 確認方法

#### 5.1 自動テスト（`tests/test_app_exit.py` に 1 件追加）

| # | 内容 | 期待値 |
|---|---|---|
| 5 | 既存のテスト 4（本物の `MainWindow` を別プロセスで閉じる）と同じ条件で、閉じる直前に `gc.collect()` を 3 回呼ぶ | 終了コード 0。出力に `Traceback`・`Error calling Python override`・`Library.init was not called` が含まれない |

テスト 5 は、`shiboken6.delete(w)` を除いた `main.py` では失敗することを確かめる。既存のテストは変えない。全件を実行し、`tests/results/feat-025_test_result.txt` に上書き保存する。

#### 5.2 カメラを使う確認（Claude Code が実行）

どちらの確認用スクリプトにも、閉じる直前に `gc.collect()` を 3 回呼ぶ処理を加えてから使う（実際に長く使った後の状態に近づけるため）。

1. `experiments/close_while_recording.py`: mp4 mid、raw mid、mp4 wait、mp4 cancel を各 2 回
2. `docs/issues/bug-016-ic4-errors-on-exit/experiments/close_repro_display.py`: MODE `none` で tab1・tab2・tab3・tab5・device を各 2 回

合格: 18 回とも終了コード 0、`Traceback` と `Library.init was not called` が 0 件。1 は design.md 9.2 の合格条件も満たす。

#### 5.3 本物の画面での確認（ユーザーが実行）

design.md 9.3 の 1〜3 を、1 からやり直す。合格: それぞれの条件を満たし、ターミナルに `Traceback`・`Error calling Python override`・`Library.init was not called`・`中止 (コアダンプ)` が出ない。終了コードは 5.1・5.2 節で確かめる。

### 6. 確認の結果

- **自動テスト**（2027-01-02）: 320 passed, 1 skipped（`tests/results/feat-025_test_result.txt`）。テスト 5 は、`shiboken6.delete(w)` を除いた `main.py` では、同じエラーが 6 件出て失敗する
- **カメラを使う確認（5.2 節）**（2027-01-02 00:05〜00:08）: 18 回とも合格。終了コード 0、`Traceback`・`Error calling Python override`・`Library.init was not called` は 0 件。新しいコアダンプの記録もない

| 条件（各 2 回） | フレーム数（8 台とも CSV の行数と一致） | Yes から終了まで |
|---|---|---|
| mp4 mid | 89、99〜100 | 0.83 秒、0.98 秒 |
| raw mid | 89〜90、89 | 0.06 秒、0.06 秒 |
| mp4 wait | 0、0 | 2.29 秒、2.39 秒 |
| mp4 cancel | 157〜158、157 | - |
| tab1・tab2・tab3・tab5・device | 録画なし。閉じる時点で、対象のカメラの映像を受信中 | - |

- **本物の画面での確認（5.3 節。2027-01-02、ユーザーが実行）**: 確認 1・2 は合格、確認 3 は実施しない

  | 確認 | 結果 | 保存先 | フレーム数 | エラー表示 |
  |---|---|---|---|---|
  | 1. 録画中に × → No、最後まで録画して閉じる | 合格 | `captures/20270102-010740/` | 906〜907（期待 900 以上） | なし |
  | 2. 録画中に × → Yes | 合格 | `captures/20270102-011300/` | 329〜330（約 11 秒） | なし |
  | 3. 録画が始まる前に × → Yes | **未実施** | - | - | - |

  - 確認 1・2 とも 8 台の映像のフレーム数と CSV の行数が一致し、コアダンプと残った ffmpeg はなし。確認 2 の MP4 は、8 台とも全フレームをエラーなしで復号できた（ユーザーの目での再生は未確認）
  - 確認 1 で No を選んだことはログに残らない。手順どおりの操作とみなした
  - 確認 3 は、ユーザーの負担が大きいため取りやめた。画面なし（offscreen）のカメラ 8 台での確認（mp4 wait）で、イテレーション1・2 の各 2 回、計 4 回とも合格している。本物の画面での動作は確かめていない
