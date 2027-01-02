# Codex レビュー 08

- 日付: 2027-01-02
- 対象ファイル: `investigation.md`（書き直した計画）、`docs/requirements.md`、`docs/feature_design.md`、`docs/architecture.md`
- ストリーム名: `rev-sc-bug-018`
- フェーズ: 反復（書き直した計画の初回。`/new` の後）
- 指摘数: 高 2 / 中 1 / 低 0
- トークン実測（累計）: `"total_token_usage":{"input_tokens":621149,"cached_input_tokens":551299,"cache_write_input_tokens":0,"output_tokens":4931,"reasoning_output_tokens":1152,"total_tokens":626080}`
- rollout: `/home/digital-twin/.codex/sessions/2027/01/02/rollout-2027-01-02T02-04-45-01a2d236-0400-7532-99d8-ae8d8c92c9fc.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘

1. **高**: `feature_design.md` 7.2 に旧方式の `camera_target_ns` が残っている → `host_target_ns` に統一
2. **高**: 参照先の `debug.demoapp/s10_rec4cams.py` と、付録 A のメソッドが存在しない（以前からの参照切れ）→ 実在するファイルとメソッドに変更
3. **中**: 各カメラと PC の差 1.0 ms 以内では、カメラどうしの差は最大 2.0 ms になりうる。CSV の比較では見つからない → 判定は変えず、許容する範囲として明記。テスト 7b を追加
