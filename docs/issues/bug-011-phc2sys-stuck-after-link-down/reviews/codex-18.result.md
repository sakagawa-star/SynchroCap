# Codex レビュー結果 18

- 日付: 2026-12-11
- 対象: `experiments/max-frequency-2/criteria.md`、`judge_trial2.py`、`switch_to_default.sh`、`switch_to_maxfreq.sh`（全文）
- ストリーム: rev-sc-bug-011（gpt-6.1-sol、reasoning effort 既定）
- フェーズ: 全文ゲート（/new を実施して新しい会話で依頼）
- 指摘数: 高 0 / 中 1 / 低 0
- トークン実測（会話の累積）: "total_token_usage":{"input_tokens": 400847, "cached_input_tokens": 331392, "cache_write_input_tokens": 0, "output_tokens": 3176, "reasoning_output_tokens": 825, "total_tokens": 404023}
- rollout: `/home/digital-twin/.codex/sessions/2026/12/11/rollout-2026-12-11T15-45-20-01a263d9-60d9-7f21-b901-3db1bc38b044.jsonl`

## 回答（原文）

• [AGENTS.md適用]

重要度: 高 0 件／中 1 件。criteria lock の前に、以下の解消が
必要です。

1. 【中】観測が無効な対照試行について、復旧・続行と中止の条件
   が矛盾しています。

   criteria.md:114 は、既定の設定で停止している場合、手順7で
   復旧してから続行条件を確認するとしています。しかし、手順7
   が参照する「止まったまま」は、観測が有効な場合にだけ判定で
   きます。judge_trial2.py:113 も、観測が無効なら結果の分類前
   に終了します。一方、5章の中止条件は、続行条件を満たさない
   観測無効の試行を「判定不能」として終了させます。

   例えば、リンクログが欠落し、末尾60秒の標本がすべてs0だった
   場合、スクリプトは continue_after_invalid_observation:
   False を返し、「止まったまま」は出力しません。この場合、復
   旧後に続行できるのか、その時点で実験を中止するのかが確定し
   ません。

   修正案: 観測無効時は共通して中止するか、フェーズAに復旧後
   の続行を認める例外を明文化してください。例外を認める場合
   は、復旧を行う条件、復旧後の新しい確認時刻・60秒窓・ログ取
   得方法を定義し、5章の中止条件とスクリプトの案内を揃えてく
   ださい。元の試行は無効のまま扱います。

指定ファイルの全文を照合しました。前回の実ログ2件では、新スク
リプトが双方を「s0落ちの試行・復帰」と判定することを確認しま
した。切替スクリプト2本は構文確認済みです。rootでの実行・サー
ビス変更は行っていません。



