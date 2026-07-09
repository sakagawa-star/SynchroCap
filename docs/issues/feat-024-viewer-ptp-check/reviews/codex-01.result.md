**レビュー結果**

高: 1件 / 中: 1件 / 低: なし

**高: 一部カメラ取得失敗時に false OK になり得る**

[requirements.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/requirements.md:5) は「全カメラがPTP有効かつSlave」を判定する機能としているが、[design.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/design.md:130) は `device_open` 失敗を「そのカメラをスキップ」としている。既存実装も `_fetch_all_camera_settings()` で `None` を除外するため、2台中1台が取得失敗し、残り1台が `On/Slave` ならサマリーが `OK` になり得る。録画前チェックとしては致命的な false OK。

修正提案: 要件・設計に「割り当て済みカメラの取得失敗は NG」と明記する。実装方針は、失敗カメラも `N/A` 行としてテーブルに残す、または別途 `fetch_errors` を `consistency` に反映して `All Settings Match: NG` にする。テストに「2台中1台 device_open 失敗時、サマリーNG」を追加する。

**中: 録画側PTP判定とプロパティ探索仕様が一致していない**

[requirements.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/requirements.md:6) は録画開始条件 `_wait_all_slaves()` の事前確認を目的としているが、[design.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/design.md:181) は `PtpStatus` のみを読む設計。一方、実コードの録画側は `PtpStatus` の次に `GevIEEE1588Status` へフォールバックする。これにより、録画側ではSlave判定できる環境でもViewerは `N/A`/NG になり、事前確認としての一致性が崩れる。

修正提案: 「録画開始条件の事前確認」を掲げるなら、Viewerの `PtpStatus` 読み取りも録画側と同じ `["PtpStatus", "GevIEEE1588Status"]` に揃える。あえてDFK 33GR0234限定で `PtpStatus` のみとするなら、要件の目的説明から「録画側判定と同一条件」を想起させる表現を弱め、対象カメラ限定の診断表示であることを明記する。

低重要度の指摘は、依頼どおり省略しました。コード変更はしていません。