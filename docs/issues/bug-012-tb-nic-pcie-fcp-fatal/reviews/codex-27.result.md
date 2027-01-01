# Codex レビュー結果 27

- 日付: 2026-12-24
- 対象: `experiments/kernel-6/criteria.md`、同 `check_ready.sh`（driver-intree の結果、機内モード・電源モードの条件などを反映した改訂）
- ストリーム: `rev-sc-bug-012`
- フェーズ: 反復（codex-26 と同じ会話。`/new` はしていない）
- 指摘数: 高 0 / 中 1 / 低 0
- トークン（会話の累計）: 1,591,944（input 1,585,146、うち cached 1,341,785、output 6,798）。`~/.codex/sessions/2026/12/24/rollout-2026-12-24T08-36-05-01a2a543-0ed4-7ae2-81ed-2afcb2cb7373.jsonl`

## 指摘

1. 【中】「Wi-Fi に接続した回は無効」を、確認手順では検出できない。終了後の確認は rfkill の値とログだけで、電波が有効なまま接続・切断した場合を見逃す。`check_ready.sh` は `operstate` を読めないときも合格にする。修正案: 読み取りの成功を必須にし、取り込み区間の Wi-Fi の接続状態の遷移も確認する。記録を取得できない場合を有効としない条件を明記する

ほかに重大な不整合なし（driver-intree の結果、確率、解釈、比較用の記録、カメラ復元用 JSON、grub-reboot の指定）。

## 対応

`check_after.sh` を新設し、4.2 の 4 と 4.3 を改めた。`check_ready.sh` も `operstate` を読めないときは不合格にした。
