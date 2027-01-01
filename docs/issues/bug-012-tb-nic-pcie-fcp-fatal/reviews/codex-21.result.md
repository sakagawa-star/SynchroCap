# codex-21: カーネル 6.17 の実験の criteria（kernel-6）の全文ゲート（1 回目）

- 日付: 2026-12-23
- 対象: `experiments/kernel-6/criteria.md`、同 `check_ready.sh`
- ストリーム: `rev-sc-bug-012`（ペイン w1:pB、`--sandbox read-only --ask-for-approval never`）
- フェーズ: ゲート（codex-20 で高・中 0 の後、`/new` で会話をクリア）
- 指摘数: 高 0 / 中 3 / 低 0
- トークン（累積 `total_token_usage`）: input 753,883（cached 663,019）、output 4,597（reasoning 1,666）、total 758,480
- rollout: `~/.codex/sessions/2026/12/23/rollout-2026-12-23T17-05-20-01a2a1ee-ef79-7a93-95ee-06b569fed9c2.jsonl`

## 指摘（[AGENTS.md適用] あり）と対応

1. 中: `check_ready.sh` がログを取得できなくても「合格」になる → 引数と時刻を検証し、`journalctl` の失敗を不合格にした。異常系（引数なし、読めない時刻、未来の時刻、速度の誤り）で終了コード 1 になることを確かめた
2. 中: カーネルの変更でエラーの報告の設定が変わると、0 件を「減った」と誤判定しうる → 3 章の 4 に報告の設定・マスクの確認（合わなければ始めない）、5 章の Q2 に 0 件のときの確認を足した。Q1 の致命的エラーの報告も対象に含めた
3. 中: 致命的エラーで終えた後のカメラの設定の戻し方がない → 4.4 に `restore_cams.py` の実行方法、時期、完了の条件、アダプタ A に進む場合の扱いを足した
