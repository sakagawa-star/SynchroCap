# Codex レビュー 01（初回）

- 日付: 2027-01-01
- 対象ファイル: `docs/issues/feat-025-abort-recording-on-close/requirements.md`、同 `design.md`、`docs/requirements.md` 5.6、`docs/feature_design.md` 11.4
- ストリーム名: `rev-sc-feat-025`
- フェーズ: 反復（`/new` なし）
- 指摘数: 高 1 / 中 0 / 低 0
- トークン実測: 累計 287,031（input 284,421〔うち cached 240,583〕、output 2,610）
- rollout: `/home/digital-twin/.codex/sessions/2027/01/01/rollout-2027-01-01T20-10-40-01a2d0f1-d7f7-7770-9182-98320a7b8265.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘

1. **高** — ffmpeg の終了待ちがタイムアウトすると、保存未完了でもアプリが終了する設計になっている（`design.md:92`）。既存の `_cleanup()` は `wait(timeout=10)` の例外を握りつぶし、監視処理が無条件に IDLE を通知する。要求仕様の「ffmpeg が応答しない場合は閉じない」と矛盾する。
   - 修正提案: タイムアウト後も終了待ちを続け、終了を確認するまで完了を通知しない設計を明記する。異常終了時の扱いも定義し、タイムアウトを注入する検証項目を追加する。

Codex が既存メソッドをスタブで実行し、`TimeoutExpired` の後も STOPPING → IDLE が通知されることを確認した。実機テストは実施していない。
