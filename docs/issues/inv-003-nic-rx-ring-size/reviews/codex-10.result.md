# codex-10: rx-ring-sync の criteria の初回レビュー

- 日付: 2027-01-01
- 対象: `experiments/rx-ring-sync/criteria.md`、`README.md`（Status と決定事項の 2027-01-01 の行）
- ストリーム: `rev-sc-inv-003`
- フェーズ: 反復（初回。新規起動）
- 指摘数: 高 2 / 中 2 / 低 0
- トークン（累積、`total_token_usage`）: input 256418（cached 204611）、output 3441（reasoning 1467）、total 259859
- rollout: `/home/digital-twin/.codex/sessions/2027/01/01/rollout-2027-01-01T14-08-15-01a2cfa6-0a16-7782-bb09-d85e66d2a9e0.jsonl`

## 結果（[AGENTS.md適用]）と対応

1. 【高】300 秒の計数区間と、正常判定の S ≥ 300 が両立しない。F の番号抜けを数える範囲も未定義 → 合図の回数 k で評価の範囲（k = 60〜9059）を固定し、撮影の速さの確認と端まで続いたことの確認を分けた。端の欠けの扱いを定めた
2. 【高】事前の確認に失敗したときも RX を変える仕様になっている → 失敗なら RX を変えないと明記。中断時は測定の終了を待ってから RX を戻す順を定めた
3. 【中】同期の幅を最初と最後だけで確かめている → 評価の範囲の全部の k で幅を出すことにした
4. 【中】AER の監視から RX の変更・復元が外れている → 最初の RX の変更の前から復元の後までを `run_segment.sh` が監視することにした

README には重大な不整合なし。
