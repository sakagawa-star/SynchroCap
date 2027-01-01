# codex-19: カーネル 6.17 の実験の criteria（kernel-6）のレビュー

- 日付: 2026-12-23
- 対象: `experiments/kernel-6/criteria.md`、同 `check_ready.sh`
- ストリーム: `rev-sc-bug-012`（ペイン w1:pB、`--sandbox read-only --ask-for-approval never`）
- フェーズ: 反復（初回。codex-18 と同じ会話の続き、`/new` なし）
- 指摘数: 高 2 / 中 2 / 低 0
- トークン（累積 `total_token_usage`、codex-18 の分を含む）: input 881,957（cached 781,292）、output 5,043（reasoning 1,197）、total 887,000
- rollout: `~/.codex/sessions/2026/12/23/rollout-2026-12-23T15-42-12-01a2a1a2-d4db-7cf1-9dcd-3c55bde26de9.jsonl`

## 指摘（[AGENTS.md適用] あり）と対応

1. 高: `check_ready.sh` が起動時・RX 設定時の正常な `link change` も不合格にし、初回が始められない → 訂正できないエラーとリンクの変化を調べ始める時刻を分け、初回の渡し方を criteria 3 章の 6 に書いた
2. 高: `kernel-6/results` を作る手順がない → 3 章の 1 に `mkdir -p` と、保存できたことを確かめてから再起動する条件を足した
3. 中: 同時に戻した結果から「どちらを戻しても対策にならない」と言えない → 「同時に戻しても防げない。片方だけの効果は未判定」に限定した
4. 中: A の実験へ進む条件が A の criteria の「始める条件」と合わない → B の Gen2 の判定を確かめる分岐を足した
