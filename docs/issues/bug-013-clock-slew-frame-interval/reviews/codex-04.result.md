# Codex レビュー 04（bug-013）

- 日付: 2027-01-02
- 対象: 03 と同じ
- ストリーム: `rev-sc-bug-013` ／ フェーズ: 全文ゲート（`/new` の後）
- 指摘数: 高 0 / 中 3 / 低 0
- トークン: `"total_token_usage":{"input_tokens":451183,"cached_input_tokens":398916,"cache_write_input_tokens":0,"output_tokens":5477,"reasoning_output_tokens":2128,"total_tokens":456660}`
- rollout: `/home/digital-twin/.codex/sessions/2027/01/02/rollout-2027-01-02T15-10-19-01a2d505-3c30-7bc1-8896-80650a33db4c.jsonl`

## 回答

```
• [AGENTS.md適用]

  高 0 件／中 3 件。最終ゲート通過には、以下の修正が必要です。

  1. 中 — 欠番があっても J5 が合格する

     judge.py:23 は番号差を合計するため、欠番による正の値と、重複・
     逆行による負の値が相殺されます。合成データで、1 枚の欠番と 1
     枚の重複がある CSV を与えても、**J0〜J5 すべて True、総合「合
     格」**となることを確認しました。

     修正案: 各カメラの隣接する全行について、番号差が必ず 1 である
     ことを検証してください。

  2. 中 — 要求の速度上限と試験の合格条件が一致しない

     requirements.md:48 は時計を直す速さを 20 ppm
     以下としていますが、criteria.md:45
     と判定コードは、平常の補正を含む 23 ppm
     以下を許容しています。要求には、その区別が定義されていません。
     chrony の maxslewrate は、位相差を解消する slew
     の速度を制限する設定です。chrony 4.5 公式仕様
     (https://chrony-project.org/doc/4.5/chrony.conf.html#maxslewra
     te)

     修正案: 要求の 20 ppm が何を制限する値か明記し、平常の周波数補
     正を含む観測値と J3 の対応を統一してください。

  3. 中 — README が現行計画と矛盾し、再開手順を誤らせる

     README.md:29 以降は「対策未検討」「許容するずれをこれから決め
     る」としています。同じ README の目標、および investigation.md
     の確定済み要求・20 ppm の修正計画と矛盾します。冒頭の「修正計
     画は未作成」も同様です。

     修正案: 現在の状態を「修正計画作成済み、試験承認待ち」に更新
     し、再開手順を criteria.md の承認・実行へ接続してください。

  指定文書とスクリプト 6 本は全文確認しました。Shell 構文確認、
  Python 構文解析、上記の合成データ検証を実施しています。root スク
  リプトの実行、設定変更、実機録画は行っていないため、実環境での復
  旧動作は未検証です。


```

## 対応（全件反映）

1. `judge.py`: 隣り合う行の番号の差が 1 でない所を 1 つでも見つけたら J5 を不合格にした
2. `docs/requirements.md` 2.1: 20 ppm は `maxslewrate` の値で、平常の補正を含まないと明記。`criteria.md` J3 に 23 ppm の内訳を書いた
3. 案件の `README.md`: 状態、原因、対策、次にすることを今の計画に合わせた
