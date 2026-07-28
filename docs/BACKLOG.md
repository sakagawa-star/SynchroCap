# Backlog

## Open

| ID | Type | Title | Status |
|----|------|-------|--------|
| [update-001](issues/update-001-adopt-dev-template/) | Update | DEV_TEMPLATE 最新版の運用ルール取り込み | Closed |
| feat-009 | Feature | Camera Calibration - Auto Capture (Stability Trigger) | Closed |
| feat-010 | Feature | Camera Calibration - Coverage Heatmap | Closed |
| [feat-011](issues/feat-011-calibration-calculation/) | Feature | Camera Calibration - Calibration Calculation + Result Display | Closed |
| [feat-012](issues/feat-012-export-pose2sim/) | Feature | Camera Calibration - Export (Pose2Sim TOML + JSON) | Closed |
| [bug-008](issues/bug-008-heatmap-overwrite/) | Bug | ヒートマップの高密度領域が低密度領域に上書きされる | Closed |
| [feat-013](issues/feat-013-session-save-resume/) | Feature | Camera Calibration - Session Save/Resume | Closed |
| [feat-014](issues/feat-014-wide-angle-calibration/) | Feature | Camera Calibration - Wide-Angle Lens Support (8-coefficient model) | On Hold |
| [feat-015](issues/feat-015-export-improvements/) | Feature | Export Improvements - Naming Convention & Completion Notification | On Hold |
| [feat-016](issues/feat-016-toml-8-coeff-distortions/) | Feature | TOML Export — 8-Coefficient Distortions | Closed |
| [feat-017](issues/feat-017-live-view-during-recording/) | Feature | Live View During Recording | Closed |
| [feat-018](issues/feat-018-encode-quality-improvement/) | Feature | Raw→MP4 Encode Quality Improvement | Closed |
| [feat-019](issues/feat-019-lens-model-selection/) | Feature | Offline Calibration - Lens Model Selection (Normal / Wide-Angle) | Open |
| [feat-020](issues/feat-020-spec-intrinsic-guess/) | Feature | Offline Calibration - Spec-based Intrinsic Guess (--use-spec-guess) | Closed |
| [bug-009](issues/bug-009-collinear-corners-crash/) | Bug | 共線コーナーのキャプチャでキャリブレーション計算がクラッシュする | Closed |
| [feat-021](issues/feat-021-charuco-capture-guide/) | Feature | ChArUco Board Capture Guide（撮影ガイドのアプリ取り込み） | Open |

## Closed

| ID | Type | Title | Resolved |
|----|------|-------|----------|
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
