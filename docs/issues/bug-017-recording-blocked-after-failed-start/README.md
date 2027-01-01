# bug-017: 録画の開始に一度失敗すると、アプリを再起動するまで録画を始められない

- **Status**: Closed（2027-01-01）
- **Type**: Bug
- **作成日**: 2027-01-01
- **関連案件**: bug-016（調査中に見つけた）、feat-025（同じ `recording_controller.py` を変更する）

## 概要

録画の開始に失敗すると（例: PTP の同期待ちが 30 秒で時間切れ）、原因が解消した後に Start を押しても、毎回「Recording is already in progress」で失敗する。Start ボタンは押せる状態に戻るので、画面からは理由が分からない。

- **修正前の動作**: 一度失敗すると、アプリを再起動するまで録画できない
- **期待する動作**: 失敗の後は IDLE 状態に戻り、次の Start で録画できる。`docs/feature_design.md` 9.1 は、PTP Slave 待機タイムアウトと ffmpeg 起動失敗について「全体中止、エラーメッセージ表示、**IDLE状態に戻る**」と定めている

## 観測結果

`RecordingController` を偽のカメラで動かして確かめた（2027-01-01、カメラ不使用。PTP の待ち時間は 0.2 秒に短縮）。

| 回 | PTP の状態 | `prepare()` の結果 | エラーメッセージ |
|---|---|---|---|
| 1 | Master（同期していない） | 失敗、状態は ERROR | PTP synchronization failed. Slave: 0, Master: 1, Other: 0 |
| 2 | Slave（回復した） | 失敗、状態は ERROR のまま | Recording is already in progress |

その後、カメラ 8 台をつなぎ、画面側の処理も通して（表示はしない）、同じ結果を確かめた（`experiments/retry_repro.py`）。

## 再現手順

`investigation.md` の 1 節と 5.2 節を参照。

## 原因

`src/synchroCap/recording_controller.py`:

- 失敗すると `_set_error()`（864 行）が状態を `ERROR` にする
- `ERROR` から `IDLE` に戻す処理がない。`IDLE` にするのは、初期化（173 行）と録画の正常な完了（796 行）だけである
- `prepare()`（222 行）は `IDLE` 以外のとき「Recording is already in progress」として拒否する

PTP の時間切れのほか、カメラのパラメータ取得、Action Scheduler の設定、ffmpeg の起動、録画用ストリームの準備、出力フォルダの作成の失敗でも、同じ `_set_error()` を通る。

## 修正

`investigation.md` を参照。
