# Codex レビュー 07（bug-013）

- 日付: 2027-01-02
- 対象: `investigation.md`（イテレーション2）、`README.md`、`experiments/limit-slew/criteria.md`（2 回目）とスクリプト 6 本、`docs/requirements.md` 2.1
- ストリーム: `rev-sc-bug-013`（起動し直し） ／ フェーズ: 反復（解消確認）
- 指摘数: 高 0 / 中 1 / 低 0
- トークン: `"total_token_usage":{"input_tokens":586616,"cached_input_tokens":522053,"cache_write_input_tokens":0,"output_tokens":6530,"reasoning_output_tokens":2058,"total_tokens":593146}`
- rollout: `/home/digital-twin/.codex/sessions/2027/01/02/rollout-2027-01-02T16-15-45-01a2d541-2493-78b3-bc23-1d61f543f946.jsonl`

## 回答

```
• [AGENTS.md適用]

  前回の指摘は解消しました。新たに重要度「中」を1件確認しました。

  前回と同じ「1台の末尾539秒が欠落したデータ」は、今回の実装では 判
  定不能 になります。正常データは合格、完了JSONなし・録画秒数違いは
  判定不能、after終了後の200 µsのずれは不合格になることも確認しまし
  た。

  1. 中 — 1フレームだけ記録されたカメラがあると判定がクラッシュする

     judge.py:37 は各カメラの v[0] と v[-1] を参照します。しかし、
     CSVが1フレームだけの場合、隣接フレームから作る v は空になりま
     す。合成データで IndexError が発生し、判定結果が出ないことを確
     認しました。

     修正案： 記録が1フレームだけのカメラは記録不足としてJ0を不成立
     にしてください。端点参照前に空リストを確認し、総合結果を判定不
     能にする必要があります。

  Python構文確認とメモリ上の合成データ検証を実施しました。実機録
  画・システム設定変更は行っていません。


```

## 対応

1 枚しかないカメラを記録不足とし、J0 を満たさない（判定不能）ようにした。`criteria.md` の J0 にも書いた。
