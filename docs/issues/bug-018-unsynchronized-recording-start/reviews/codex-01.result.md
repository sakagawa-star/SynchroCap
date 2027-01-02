# Codex レビュー 01

- 日付: 2027-01-02
- 対象ファイル: `investigation.md`、`docs/requirements.md` 2.3・2.4、`docs/feature_design.md` 4.1・5.1・9.1・12.2、`docs/architecture.md`（オフセット計算）、feat-026 の `design.md` 9.1 テスト 4
- ストリーム名: `rev-sc-bug-018`
- フェーズ: 反復（初回）
- 指摘数: 高 1 / 中 0 / 低 0
- トークン実測（累計）: `"total_token_usage":{"input_tokens":260795,"cached_input_tokens":214788,"cache_write_input_tokens":0,"output_tokens":3328,"reasoning_output_tokens":530,"total_tokens":264123}`
- rollout: `/home/digital-twin/.codex/sessions/2027/01/02/rollout-2027-01-02T01-38-01-01a2d21d-8c3e-7241-9b68-801e4beb45e0.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘

1. **高**: `max(lows) - min(highs)` は、観測から確定できる時計差の下限。3 ミリ秒以下でも、実際の時計差が 3 ミリ秒以下とは限らない。模擬実行では、実際の差が 3.5 ミリ秒（往復 0.7 ミリ秒）と 6 ミリ秒（往復 8 ミリ秒、非対称）のどちらも成功と判定された。修正提案: 時計差の上限を区間から評価し、許容差以内と確認できなければ再測定か中止。見逃し条件を自動テストに追加

確認された点: 旧方式の原因分析は妥当。修正案の区間式と符号は正しく、同期済みなら命令順序による開始ずれを除去できる。元スクリプトの閾値判定は、カメラと PC の差に対するもので、カメラ間の差を直接見るものではない。

## 対応

判定を `max(highs) - min(lows)`（差の最大の可能性）に変え、往復の上限を 1.5 ミリ秒、測定回数の上限を 10 回にした。見逃し条件をテスト 5・6 に追加。元スクリプトの確認の説明を訂正。
