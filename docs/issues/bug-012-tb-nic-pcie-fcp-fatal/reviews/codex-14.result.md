# codex-14: Gen2 の長時間実験の criteria（gen2-long-run）の初回レビュー

- 日付: 2026-12-23
- 対象: `experiments/gen2-long-run/criteria.md`、`run_once.sh`
- ストリーム: `rev-sc-bug-012`（ペイン w1:pB）
- フェーズ: 反復（初回。codex を起動し直した後の新しい会話）
- 指摘数: 高 0 / 中 3 / 低 0
- トークン（累積 `total_token_usage`）: input 427,141（cached 351,184）、output 3,354（reasoning 1,273）、total 430,495
- rollout: `~/.codex/sessions/2026/12/23/rollout-2026-12-23T11-34-56-01a2a0c0-712f-7182-8201-1e32ad39c670.jsonl`

## 起動し直した経緯

1 回目の依頼の途中で、codex がコマンドの実行の許可を求めて止まった。プロセスは `codex resume …` で、CLAUDE.md で必須の `--sandbox read-only --ask-for-approval never` が付いていなかった（いつからかは不明。codex-10〜13 もこの状態だった可能性がある。その間、codex はファイルを変更していないと報告している）。許可せずに中断し、`/quit` の後、必須の指定で起動し直して最初から依頼した。

## 回答の要旨（[AGENTS.md適用] あり）

1. **中**: 集計区間が link-speed criteria の「T0 + 10 秒〜T0 + 590 秒」のままで、3570 秒の下限と合わない。修正案: 「T0 + 10 秒〜T0 + 3590 秒」と明記する
2. **中**: 結果のディレクトリを作る手順がない。修正案: 準備に `mkdir -p` を加える
3. **中**: 中断したときに記録のプロセスが残り、カーネルログも保存されない。修正案: INT・TERM・EXIT の後始末を定義する

## 対応（2026-12-23）

3 件とも反映した。

1. criteria 4.3 に本実験の区間を明記
2. criteria 3 章に `mkdir -p` を追加
3. `run_once.sh` に後始末（取り込みと記録の停止、カーネルログの保存）を追加。模擬の取り込みで、正常終了・途中の SIGTERM・開始直後の SIGTERM の 3 通りを試し、プロセスが残らないことを確認
