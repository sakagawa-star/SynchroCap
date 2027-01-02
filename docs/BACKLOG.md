# Backlog

## Open

| ID | Type | Title | Status | 備考 |
|----|------|-------|--------|------|
| [feat-014](issues/feat-014-wide-angle-calibration/) | Feature | Camera Calibration - Wide-Angle Lens Support (8-coefficient model) | On Hold | カメラ映像が撮れないため手動テスト不可。実装・自動テスト完了済み |
| [feat-015](issues/feat-015-export-improvements/) | Feature | Export Improvements - Naming Convention & Completion Notification | On Hold | feat-014 と同じ理由（手動テスト不可） |
| [feat-019](issues/feat-019-lens-model-selection/) | Feature | Offline Calibration - Lens Model Selection (Normal / Wide-Angle) | Open | |
| [feat-021](issues/feat-021-charuco-capture-guide/) | Feature | ChArUco Board Capture Guide（撮影ガイドのアプリ取り込み） | Open | 撮影ガイドは参考資料として整備済み（`issues/feat-021-charuco-capture-guide/capture_guide.md`）。アプリへの取り込み方は未定 |
| [bug-010](issues/bug-010-atlantic-phc-time-jump/) | Bug | PTP グランドマスター NIC（AQC107 / atlantic）の PHC が約 4.29 秒飛んで戻る | On Hold | 対策方針: atlantic ドライバに負の mac_adj を 0 に切り詰めるパッチを当て、DKMS で入れ替える。実機確認のフェーズ2が不合格（カメラ一覧の記録誤り）。bug-011 を先に対応し、その後イテレーション3で測り直す |
| [bug-015](issues/bug-015-camera-all-frames-incomplete/) | Bug | カメラ 05520128 の全フレームが「一部が届かない」として捨てられ、映像が 1 枚も残らないことがある | In Progress | 2027-01-01 起票。2027-01-02 に再現し、原因を特定: 撮影の開始でカメラが異常な状態になり、全フレームの最後のパケットを送らない（290 回中 8 回）。撮影を始め直すと直る。録画の前に試し撮りして避ける修正計画の Codex レビュー収束。実装の前に、販売元アルゴを通して製造元へ問い合わせる（2027-01-02 に送信済み、回答待ち） |

## Closed

| ID | Type | Title | Resolved |
|----|------|-------|----------|
| [feat-028](issues/feat-028-frame-matching/) | Feature | MP4 に書く前に、全カメラの同じ瞬間の画像を突き合わせる | 2027-01-02 |
| [feat-027](issues/feat-027-recording-result-check/) | Feature | 録画の失敗を画面に出す。CSV と映像のフレームを必ず対応させる | 2027-01-02 |
| [bug-013](issues/bug-013-clock-slew-frame-interval/) | Bug | PC の時計が急に直されると、カメラの撮影の間隔がずれる（chrony の直す速さを 5 ppm に制限して対策） | 2027-01-02 |
| [feat-026](issues/feat-026-recording-time-display/) | Feature | 録画が始まるまでの秒数と、録画中の秒数を画面に出す | 2027-01-02 |
| [bug-018](issues/bug-018-unsynchronized-recording-start/) | Bug | 録画の開始がカメラ間でそろわない（毎回 2〜5 ミリ秒、まれに 0.75 秒） | 2027-01-02 |
| [feat-025](issues/feat-025-abort-recording-on-close/) | Feature | 録画中にウィンドウを閉じたら、確認のうえ録画を打ち切って保存してから終わる | 2027-01-02 |
| [bug-017](issues/bug-017-recording-blocked-after-failed-start/) | Bug | 録画の開始に一度失敗すると、アプリを再起動するまで録画を始められない | 2027-01-01 |
| [bug-016](issues/bug-016-ic4-errors-on-exit/) | Bug | SynchroCap が終了時に異常終了（コアダンプ）し、`Library.init was not called` が大量に表示される | 2027-01-01 |
| [inv-003](issues/inv-003-nic-rx-ring-size/) | Investigation | GigE カメラ受信用 NIC の受信バッファ（rx ring）の設定は必要か、必要なら値はいくつか（不要。既定の 2048 のままでよい） | 2027-01-01 |
| [bug-014](issues/bug-014-camera-stays-unreachable/) | Bug | カメラ 05520125 が「届かない（unreachable）」のまま開けなくなる | 2027-01-01 |
| [bug-012](issues/bug-012-tb-nic-pcie-fcp-fatal/) | Bug | カメラ 8 台の受信中（50 fps・30 fps）に、Thunderbolt 接続の NIC が PCIe の致命的エラー（FCP）で止まる（Gen2 に下げて対策。原因は特定できず切り上げ） | 2027-01-01 |
| [bug-011](issues/bug-011-phc2sys-stuck-after-link-down/) | Bug | GM のリンク断の後、phc2sys が同期に戻らなくなる | 2026-12-15 |
| [update-007](issues/update-007-ptp4l-doc-examples/) | Update | ptp4l の起動コマンドと設定例を実構成に合わせて修正 | 2026-12-08 |
| [update-006](issues/update-006-phc2sys-direction/) | Update | PTP 手順の phc2sys の向きを実構成（システム時計→PHC）に修正 | 2026-12-08 |
| [update-005](issues/update-005-adopt-herdr-review/) | Update | DEV_TEMPLATE 改訂の取り込み（Herdr レビュー方式ほか） | 2026-08-28 |
| [update-004](issues/update-004-readme-refresh/) | Update | README.md の最新化（feat-016〜024 の追従） | 2026-07-29 |
| [update-003](issues/update-003-doc-update-flow/) | Update | ドキュメント更新フロー（update-XXX 案件）の明文化 | 2026-07-28 |
| [update-002](issues/update-002-single-source-backlog/) | Update | 案件進捗管理の BACKLOG 一本化（CLAUDE.md の二重管理解消） | 2026-07-28 |
| [update-001](issues/update-001-adopt-dev-template/) | Update | DEV_TEMPLATE 最新版の運用ルール取り込み | 2026-07-28 |
| [bug-009](issues/bug-009-collinear-corners-crash/) | Bug | 共線コーナーのキャプチャでキャリブレーション計算がクラッシュする | 2026-06-10 |
| [feat-020](issues/feat-020-spec-intrinsic-guess/) | Feature | Offline Calibration - Spec-based Intrinsic Guess (--use-spec-guess) | 2026-06-09 |
| [feat-018](issues/feat-018-encode-quality-improvement/) | Feature | Raw→MP4 Encode Quality Improvement | 2026-03-27 |
| [feat-017](issues/feat-017-live-view-during-recording/) | Feature | Live View During Recording | 2026-03-23 |
| [feat-016](issues/feat-016-toml-8-coeff-distortions/) | Feature | TOML Export — 8-Coefficient Distortions | 2026-03-21 |
| [feat-013](issues/feat-013-session-save-resume/) | Feature | Camera Calibration - Session Save/Resume | 2026-03-18 |
| [bug-008](issues/bug-008-heatmap-overwrite/) | Bug | ヒートマップの高密度領域が低密度領域に上書きされる | 2026-03-18 |
| [feat-012](issues/feat-012-export-pose2sim/) | Feature | Camera Calibration - Export (Pose2Sim TOML + JSON) | 2026-03-18 |
| [feat-011](issues/feat-011-calibration-calculation/) | Feature | Camera Calibration - Calibration Calculation + Result Display | 2026-03-18 |
| [feat-010](issues/feat-010-coverage-heatmap/) | Feature | Camera Calibration - Coverage Heatmap | 2026-03-11 |
| [feat-009](issues/feat-009-manual-capture-calibration/) | Feature | Camera Calibration - Auto Capture (Stability Trigger) | 2026-03-09 |
| [feat-024](issues/feat-024-viewer-ptp-check/) | Feature | Camera Settings Viewer - PTP Consistency Check | 2026-07-09 |
| [feat-023](issues/feat-023-viewer-exposure-check/) | Feature | Camera Settings Viewer - Exposure Consistency Check | 2026-07-08 |
| [feat-022](issues/feat-022-gui-lens-model-selection/) | Feature | GUI Calibration - Lens Model Selection (Normal / Wide) | 2026-07-08 |
| [bug-007](issues/bug-007-calibration-spinbox-wheel-scroll/) | Bug | Calibration Board Settings 誤操作防止 | 2026-03-05 |
| [feat-008](issues/feat-008-camera-calibration/) | Feature | Camera Calibration - Live View with Board Detection | 2026-03-05 |
| [inv-002](issues/inv-002-device-timestamp-meaning/) | Investigation | device_timestamp_ns の意味の切り分け | 2026-02-25 |
| [feat-007](issues/feat-007-camera-settings-viewer/) | Feature | Camera Settings Viewer (Tab4) | 2026-02-23 |
| [feat-006](issues/feat-006-8cam-multi-view/) | Feature | Multi Viewの8カメラ対応 | 2026-02-12 |
| [feat-005](issues/feat-005-6cam-channel-manager/) | Feature | Channel Managerの6カメラ対応 | 2026-02-11 |
| [feat-004](issues/feat-004-raw-recording-in-app/) | Feature | 本番アプリへのRaw形式録画機能追加 | 2026-02-11 |
| [feat-003](issues/feat-003-raw-file-toolkit/) | Feature | Rawファイル検証・変換ツール | 2026-02-11 |
| [feat-002](issues/feat-002-raw-file-recording/) | Feature | ヘッダ付きRawファイル形式での録画対応 | 2026-02-11 |
| [bug-001](issues/bug-001-cannot-restart-recording-after-duration/) | Bug | Duration経過後に録画再開できない | 2026-02-05 |
| [feat-001](issues/feat-001-csv-frame-timestamp-logging/) | Feature | フレームタイムスタンプのCSV記録 | 2026-02-06 |
| [bug-002](issues/bug-002-start-delay-included-in-recording-duration/) | Bug | Start after遅延が録画時間に含まれる | 2026-02-09 |
| [bug-003](issues/bug-003-trigger-properties-not-found/) | Bug | Triggerプロパティが見つからない | 2026-02-09 |
| [inv-001](issues/inv-001-pixelformat-trigger-investigation/) | Investigation | PixelFormat/Trigger設定の検証 | 2026-02-09 |
| [bug-004](issues/bug-004-framerate-not-applied-with-action-scheduler/) | Bug | フレームレート設定が反映されない場合がある | 2026-02-09 |
| [bug-005](issues/bug-005-incorrect-expected-frames-in-report/) | Bug | Recording Reportのexpected値が間違っている | 2026-02-09 |
| [bug-006](issues/bug-006-incorrect-mp4-framerate/) | Bug | MP4ファイルのフレームレートが正しくない | 2026-02-10 |

## ステータス凡例

- **Open**: 起票済み・未着手
- **In Progress**: 調査・実装中
- **Review**: レビュー中
- **On Hold**: 一時中止（凍結）。再開する場合も、そのまま中止する場合もある。On Hold にする際は、Open 表の備考に日付・理由・再開点を記録し、案件フォルダの README.md のステータスも On Hold に更新する（README.md が未作成の案件では、概要と現在のステータスを記した README.md を作成して記録する）
- **Closed**: 完了
- **Cancelled**: 取りやめ・破棄（ドキュメントは履歴として残す）

2表運用（update-002）との対応: Open 表に置けるステータスは Open / In Progress / Review / On Hold。Closed / Cancelled になった行は Open 表から削除し、Closed 表へ Resolved 日付付きで移動する（Cancelled の場合も取りやめ日を Resolved 列に記録する）。
