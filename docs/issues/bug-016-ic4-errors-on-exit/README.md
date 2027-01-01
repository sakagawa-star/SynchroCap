# bug-016: SynchroCap が終了時に異常終了（コアダンプ）し、`Library.init was not called` が大量に表示される

- **Status**: Closed（2027-01-01）
- **Type**: Bug
- **作成日**: 2027-01-01
- **関連案件**: inv-003、bug-012（表示が出た実験）、feat-025（録画中の終了）

## 概要

- **SynchroCap 本体**: マルチビュー（Tab3）でカメラが映っている状態でウィンドウを閉じると、下の表示が大量に出た後、「中止 (コアダンプ)」で異常終了する
- **測定用のスクリプト**: 終わるときに同じ文面のエラーが大量に出る。異常終了はせず、測定や保存の結果には影響しない

```
Exception ignored in: <function Grabber.__del__ at 0x...>
...
RuntimeError: Library.init was not called
```

## 観測結果

| プログラム | 表示 |
|---|---|
| `tools/inv003_rx_ring_capture.py` | 出る。1 回の実行で 25 件（2027-01-01、inv-003 の `s1-run.log`） |
| inv-003 `experiments/rx-ring-size/ptp_wait.py` | 出る。1 回の実行で 9 件（同上） |
| SynchroCap 本体（`src/synchroCap/main.py`） | 出る。その後 SIGABRT で異常終了（2027-01-01 17:55、ユーザーが Tab3 に 8 台を映した後に終了） |

- 本体の表示は `Exception ignored on calling ctypes callback function: <... frames_queued_fn ...>` で、8 台分のコールバック（`src/synchroCap/ui_multi_view.py:44` の `sink.pop_output_buffer()`）から出ている
- 本体の異常終了は `coredumpctl` に 10 件ある（2026-12-31 00:06〜2027-01-01 17:55）。どれも `python main.py` の SIGABRT で、`libic4core.so + 0x6fafc` からの `abort`。記録に残っている範囲だけで、それより前の回数は分からない。別に 2026-12-09 13:46 の SIGSEGV が 1 件あるが、落ちた場所が違い、同じ原因かは不明
- スクリプトの対象は `Grabber`、`DeviceInfo`、`Sink`、`PropertyMap` の 4 種類
- inv-003 の測定では、結果の保存（`saved:` の表示）の後に出ており、終了コードにも影響しない
- ライブラリ: imagingcontrol4 1.4.0.3240

## 再現手順

本体（2027-01-01 17:55 の手順）:

1. `bash ~/bin/start_camera_aurora2.sh` で起動する
2. Tab3（Multi View）を開き、カメラの映像を映す
3. Tab3 のままウィンドウを閉じる → エラーが大量に出て「中止 (コアダンプ)」

スクリプト（カメラの状態を読むだけで、設定は変えない）:

```bash
micromamba run -n SynchroCap python docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/ptp_wait.py
```

## 原因と修正

`investigation.md` を参照。起票時の「Tab2 の映像は閉じるときに止めている」という見立ては誤りで、Tab2 の映像も止めていなかった。Tab2 の映像は起動時に始まるため、タブを切り替えずに閉じても異常終了する。

## 対象外

- 録画中にウィンドウを閉じた場合: feat-025 で扱う（2027-01-01、ユーザーの決定）
- 測定用のスクリプト: 表示だけで実害がないため変更しない
