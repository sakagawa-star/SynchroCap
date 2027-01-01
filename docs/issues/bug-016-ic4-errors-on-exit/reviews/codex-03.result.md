# Codex レビュー 03（全文ゲート）

- 日付: 2027-01-01
- 対象ファイル: `docs/issues/bug-016-ic4-errors-on-exit/investigation.md`
- ストリーム名: `rev-sc-bug-016`
- フェーズ: ゲート（`/new` を実施し、新しい会話で依頼）
- 指摘数: 高 0 / 中 1 / 低 0
- トークン実測: 累計 320,378（input 317,955〔うち cached 278,320〕、output 2,423）
- rollout: `/home/digital-twin/.codex/sessions/2027/01/01/rollout-2027-01-01T18-56-28-01a2d0ad-e9f1-7033-9dff-0483c0b3c0c1.jsonl`
- `[AGENTS.md適用]` マーカー: あり

## 指摘

1. **中** — QApplication の解放順序が、修正コード・設計・テストで一致していない。3.2 節は `_run_app()` から戻れば QApplication が解放されると説明し、3.4 節も「QApplication → IC4」の終了順を規定しているが、PySide6 6.8.3 では関数復帰後も QApplication は生存していた。5.1 節のテスト 3 は偽物に置き換えるため、この相違を検出できない。
   - 修正提案: 必要な保証が「IC4 オブジェクトを Library.exit() より先に解放すること」なら、その条件に説明・設計・テストを統一する。QApplication の先行破棄も必要なら手順を追加する。いずれも実際の Qt を使う検証を含める。

ほかに重大な矛盾・参照切れ・欠落なし。カメラを使う実機検証は実施していない。
