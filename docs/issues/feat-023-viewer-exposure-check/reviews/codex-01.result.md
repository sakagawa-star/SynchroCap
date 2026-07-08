レビュー結果です。致命度のある不整合だけ挙げます。

**高**
- [requirements.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/requirements.md:31>) は `ExposureAuto` 読み取り失敗時に Exposure列を `N/A` 表示と定義していますが、[design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:108>) は `auto_exposure != "Off"` をすべて `Auto` にしており、`"N/A"` も `Auto` 扱いにしています。エラーハンドリング表とテスト設計も同じ矛盾を含みます。
  - 影響: 受け入れ基準「読み取り失敗時に N/A」を満たせず、実装者が要求と設計のどちらを正とするか判断できません。
  - 修正提案: `_read_exposure()` の仕様を `auto_exposure == "N/A" -> "N/A"`、`auto_exposure != "Off" -> "Auto"` に分ける。design の ADR、エラーハンドリング表、テストケースの「AE=N/Aで Auto」も `N/A` に修正する。

**中**
- [requirements.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/requirements.md:53>) は「設定取得成功カメラ数 0 または 1」で Match行のExposure列を `OK` としていますが、[design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:206>) はカメラ0台では既存動作としてテーブル空・メッセージ表示としています。
  - 影響: 0台時に Match行を出すのか出さないのかが矛盾し、受け入れ判定が割れます。
  - 修正提案: 要求を「0台は既存動作で Match行なし、1台のみ全列OK」に修正する。もしくは本当に0台でも Match行を出すなら設計を変更する。

- [requirements.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/requirements.md:85>) は変更対象を `src/synchroCap/ui_camera_settings_viewer.py` のみに限定していますが、[design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:253>) は `tests/test_camera_settings_viewer_exposure.py` 新規作成、さらに [design.md](</home/sakagawa/git/SynchroCap/docs/issues/feat-023-viewer-exposure-check/design.md:260>) は結果ファイル保存を要求しています。
  - 影響: 実装時に「テスト追加してよいのか」が要求上ブロックされます。
  - 修正提案: requirements の制約を「アプリ本体の変更対象は `ui_camera_settings_viewer.py` のみ。テスト追加は可」に変更する。結果ファイル保存が運用上不要なら design から削除する。

**低**
- 該当なし。
---
## メタ情報・対応方針（Claude Code追記）
- 日付: 2026-07-08 / 対象: feat-023 requirements.md, design.md / session id: 019f409d-0a4b-7f60-9d55-639a2090b619 / 初回
- 高（AE読み取り失敗時のN/A vs Auto矛盾）: design.md を要求に合わせ修正（`auto_exposure=="N/A"` → `"N/A"` を返す分岐を追加、ADR・エラーハンドリング表・テスト設計も更新）
- 中（0台時のMatch行）: requirements.md FR-003 を「0台は既存動作でMatch行なし、1台のみ全列OK」に修正
- 中（テスト追加と変更対象制約の矛盾）: requirements.md 1.5 を「アプリ本体は1ファイルのみ、tests/配下の追加は許可」に修正
