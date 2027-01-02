# Codex レビュー 01

- 日付: 2027-01-02
- 対象ファイル: investigation.md、docs/requirements.md（2.6・5.3）、docs/feature_design.md（変更した章）、docs/architecture.md（録画フロー）
- ストリーム名: `rev-sc-bug-015`
- フェーズ: 初回
- 指摘数: 高 1 / 中 1 / 低 0
- トークン実測（累計）: 02 に記載
- rollout: `/home/digital-twin/.codex/sessions/2027/01/02/rollout-2027-01-02T13-20-40-01a2d4a0-d7a4-7552-8b7b-2406139b853d.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘と対応

1. （高）分割後の `_schedule_action()` で `prop_map` が未定義 → 分割後の 2 つのメソッドを完全なコードで載せた
2. （中）試し撮りの最後の 1 枚が欠けると、CSV が 1 から始まらず、要求に反する → 番号の基準は変えず、要求仕様書 2.6 に例外を明記した。基準を「本番で最初に届いたフレーム」にすると、本番の 1 枚目が欠けたことが分からなくなるため
