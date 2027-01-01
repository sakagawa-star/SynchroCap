# codex-03: きっかけの実験の基準（解消確認 2）

- 日付: 2027-01-01
- 対象: `experiments/trigger/` の `criteria.md`・`run.sh`・`probe.py`・`judge.py`
- ストリーム: `rev-sc-bug-014`、フェーズ: 反復
- 指摘数: 前回の 2 件のうち 1 件解消、残り 高 0 / 中 1 / 低 0
- トークン（累積）: `"total_token_usage":{"input_tokens":460895,"cached_input_tokens":412891,"cache_write_input_tokens":0,"output_tokens":5887,"reasoning_output_tokens":1937,"total_tokens":466782}`（/home/digital-twin/.codex/sessions/2027/01/01/rollout-2027-01-01T12-53-50-01a2cf61-e944-7470-9fc2-df9664c5875f.jsonl）

## 結果


• [AGENTS.md適用]

前回の2件のうち、1件は解消、1件は未解消です。重要度「中」が1件残っ
ています。

1. 無効の回でも次へ進む：解消

   judge.py の load() に有効性検査が集約され、run.sh:42 が各回の直
   後に --one を実行し、無効なら停止することを確認しました。全体判
   定も同じ検査を使っています。

2. 動作中のスレッドを残してSDKを終了する：未解消（中）

   通常の終了経路では、生存確認と os._exit(2) が追加され、解消して
   います。ただし、probe.py:87 の早期終了経路が残っています。

   スレッド開始後、READY前の1.1秒間にリンク断を検出すると、
   sys.exit(1) が停止・join処理を経由せず、SDKの終了処理へ進みま
   す。この時点では sample や、Bの try_open が動作中になり得るた
   め、前回と同じ競合が起こり得ます。

   修正案： スレッド開始後の早期中止も共通の終了処理に流し、停止要
   求→期限付きjoin→生存時はSDK終了を避けた異常終了、という順序を必
   ず通してください。

変更に伴う別の重大な問題は見当たりません。スクリプトの実行・sudo・
カメラ操作・ファイル変更は行っていません。
