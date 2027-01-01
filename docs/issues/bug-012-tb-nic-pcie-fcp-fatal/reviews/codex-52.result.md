# Codex レビュー結果 52

- 日付: 2026-12-31
- 対象: `experiments/app-recording-load/criteria.md`（`trig_check.py`・`check_recording.py`・`experiment_log.md`、前の基準 `experiments/app-recording/` を含む）
- ストリーム: `rev-sc-bug-012`
- フェーズ: 初回の全文レビュー（`/new` を実施）
- 指摘数: 高 0 / 中 3 / 低 0
- トークン: 695,769（input 690,281、うち cached 613,584、output 5,488）。`~/.codex/sessions/2026/12/31/rollout-2026-12-31T01-15-04-01a2c7bb-d2da-7451-bad2-8631f1702e0b.jsonl`

## 指摘と対応

1. 中: ゲイン・ホワイトバランスが保存値であることを確かめていない → `trig_check.py` に保存値との照合と記録を加え、違えば測らずに終わることを criteria に書いた
2. 中: 準備の測定の不合格から「FPS 50・Trigger 30 で撮れない」と結論している → 原因は決められないと改め、フレーム番号の飛びを記録して切り分けの手がかりにした
3. 中: 3 章の置き換えで、時刻付きの起動ログを取る手順が抜けた → 前の基準の起動のコマンドを引き継ぎ、ログが書かれていることを開始の条件に加えた
