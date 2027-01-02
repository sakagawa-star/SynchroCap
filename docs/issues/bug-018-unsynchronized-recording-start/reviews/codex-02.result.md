# Codex レビュー 02

- 日付: 2027-01-02
- 対象ファイル: `experiments/common-start/` の criteria.md、clock_check.py、run_a.py、run_b.py
- ストリーム名: `rev-sc-bug-018`
- フェーズ: 反復（実験の判定基準の初回。`/new` の後）
- 指摘数: 高 0 / 中 3 / 低 0
- トークン実測（累計）: `"total_token_usage":{"input_tokens":268583,"cached_input_tokens":229790,"cache_write_input_tokens":0,"output_tokens":3358,"reasoning_output_tokens":1519,"total_tokens":271941}`
- rollout: `/home/digital-twin/.codex/sessions/2027/01/02/rollout-2027-01-02T01-53-39-01a2d22b-dcd7-7f30-a725-ace27fbad52d.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘

1. **中**: run_a.py が録画ごとの合否を見ずに回数で終わり、無効の回の録り直しと「無効が合計 2 回を超えたら中断」ができない。CSV の欠落も無効に含まれる → 録画ごとに判定し、CSV の欠落は不合格に変更
2. **中**: 判定に使った CSV が一時フォルダごと消え、後から確かめられない → CSV と判定の材料を results/ に保存
3. **中**: 実験B の「120 秒以内」を超えても B4 が合格になり得る → 8 台の最終確認が終わった時刻で判定

（旧案「時計の差を測って足す」の解消確認は、案ごと取り下げたため保存していない）
