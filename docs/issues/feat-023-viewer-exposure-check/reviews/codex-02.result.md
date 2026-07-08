**高**
なし。

**中**
- 前回指摘「テスト追加と変更対象ファイル制約の矛盾」が、まだ設計書側に残っています。要求仕様では [requirements.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/requirements.md:85>) で「アプリ本体は1ファイルのみ、tests配下とtests/results配下は許可」に修正済みです。一方、設計書は [design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:17>) で「変更対象は1ファイルのみ」と書き、さらに [design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:221>) で「入出力ファイルなし」としていますが、[design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:256>) と [design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:263>) ではテストファイル新規作成と結果ファイル保存を要求しています。
  - 影響: 実装者が `tests/test_camera_settings_viewer_exposure.py` と `tests/results/feat-023_test_result.txt` を作ってよいか、設計書単体では判断が割れます。
  - 修正提案: `design.md` も要求仕様に合わせて、「アプリケーション本体の変更対象は `src/synchroCap/ui_camera_settings_viewer.py` のみ。テストコードとテスト結果ファイルは対象外として追加可」と明記する。`1.6 ファイル・ディレクトリ設計` も「アプリ実行時の入出力ファイル・設定ファイルなし。テスト結果ファイルは tests/results に保存」に修正する。

**低**
なし。

前回指摘のうち、`ExposureAuto` 読み取り失敗時に `N/A` 表示する矛盾は解消済みです。0台時の Match行有無の矛盾も解消済みです。残りは上記の変更対象ファイル制約だけです。
---
## メタ情報・対応方針（Claude Code追記）
- 日付: 2026-07-08 / 対象: 同上 / session id: 019f409d-0a4b-7f60-9d55-639a2090b619 / 再レビュー(2回目)
- 中（design.md側の変更対象記述の残存矛盾）: design.md 1.2 にテストファイル追加を明記、1.6 をアプリ入出力とテスト結果ファイルに区別して修正
