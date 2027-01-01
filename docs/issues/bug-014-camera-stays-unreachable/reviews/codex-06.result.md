# codex-06: きっかけの実験の基準（ゲートの解消確認）

- 日付: 2027-01-01
- 対象: `experiments/trigger/` の `criteria.md`・`run.sh`・`probe.py`・`judge.py`
- ストリーム: `rev-sc-bug-014`、フェーズ: ゲート（同じ会話で解消確認）
- 指摘数: 高 0 / 中 0 / 低 0（収束）
- トークン（累積）: `"total_token_usage":{"input_tokens":264926,"cached_input_tokens":225838,"cache_write_input_tokens":0,"output_tokens":3802,"reasoning_output_tokens":1932,"total_tokens":268728}`（/home/digital-twin/.codex/sessions/2027/01/01/rollout-2027-01-01T12-59-13-01a2cf66-d7c8-7b42-8436-67621f139d12.jsonl）

## 結果


• [AGENTS.md適用]

前回の2件はいずれも 解消しています。

1. SDK停止時に待機・後始末が進まない問題：解消
   timeout -k 3 により、8台の確認は35秒、各回は90秒で外側から終了
   させます。後始末の確認にも同じ期限が適用され、異常時は警告して
   終了する構成になっています。

2. 中断・異常終了した実験を有効と判定する問題：解消
   各プロセスの正常終了と各回の有効性を4回とも確認した後にだけ
   complete を作成し、全体判定ではその存在を必須にしています。SDK
   終了処理で失敗した場合も作成されません。criteria.md の記述とも
   整合しています。

変更点に新たな重大な問題は認めません。残存指摘：高0件・中0件。

静的確認のみで、スクリプト実行・sudo・カメラ操作は行っていません。
