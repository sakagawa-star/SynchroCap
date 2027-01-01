# Codex レビュー 06（イテレーション2 の修正計画、全文）

- 日付: 2027-01-01
- 対象ファイル: `docs/issues/feat-025-abort-recording-on-close/investigation.md`、同 `requirements.md` 5 節、同 `design.md` 2・3・10 節、`docs/feature_design.md` 11.4、`docs/TECH_STACK.md` の shiboken6 の行
- ストリーム名: `rev-sc-feat-025`
- フェーズ: ゲート（`/new` を実施してから、初回から全文を依頼）
- 指摘数: 高 0 / 中 1 / 低 0
- トークン実測: 累計 357,630（input 355,498〔うち cached 299,815〕、output 2,132）
- rollout: `/home/digital-twin/.codex/sessions/2027/01/01/rollout-2027-01-01T23-50-40-01a2d1bb-42c1-77d0-ba66-0220d354999c.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘

1. **中** — 本物の画面での再確認の手順に、今回の不具合が出た終了操作がない。`design.md` 9.3 の 1 は「No → 録画が最後まで終わる」で止まり、録画の完了後に閉じる処理を確かめずに合格にできる。自動の確認は OpenGL の描画を外しているので、本物の画面での終了の確認が必要である。
   - 修正案: 1 に「録画完了後、プレビューが戻ってから再度 × で閉じ、エラー表示なし・終了コード 0 を確認する」を追加する。

ほかに重大な矛盾・参照切れ・欠落はなし。コードの変更・テストの実行は行っていない。
