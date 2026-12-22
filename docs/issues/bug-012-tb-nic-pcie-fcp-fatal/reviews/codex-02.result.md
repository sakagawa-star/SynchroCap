# codex-02: bug-012 investigation.md イテレーション1 の全文ゲート

- 日付: 2026-12-18
- 対象: `docs/issues/bug-012-tb-nic-pcie-fcp-fatal/investigation.md`（出典照合: 同 `README.md`、`docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/experiment_log.md`、同 `results/2-1-4096-try1-*`）
- ストリーム: `rev-sc-bug-012`（ペイン w1:pB）
- フェーズ: ゲート（codex-01 で高・中 0 の後、`/new` を送って会話をクリア。`/new` で「Where should the new conversation run?」のダイアログが出たため、ユーザーの指示で「1. Use current Git worktree」を選んだ）
- 指摘数: 高 1 / 中 0 / 低 0
- トークン（累積 `total_token_usage`）: input 326,287（cached 260,013）、output 2,194（reasoning 552）、total 328,481
- rollout: `~/.codex/sessions/2026/12/18/rollout-2026-12-18T17-02-58-01a2882c-fb16-7603-88bc-5c0a721fc680.jsonl`

## 依頼文

docs/REVIEW_CRITERIA.md および docs/BUGFIX_STANDARD.md の基準に従い、以下のドキュメントをレビューせよ: docs/issues/bug-012-tb-nic-pcie-fcp-fatal/investigation.md 。requirements.md / design.md を変更した場合はそれらもレビュー対象に含めること（今回は変更なし）。本ドキュメントは対話ベースのレビューを経ている。今回は最終ゲートとして、文書全体の整合性（セクション間の矛盾、参照切れ、抜け）を含めて全文を確認して。補足: （codex-01 と同じ）

## 回答

[AGENTS.md適用]

重要度：高 — カーネル切り戻しの参照先を解決できません。

investigation.md:103 の aurora2-kernel-nvidia-env は、所在・参照方法が記載されておらず、リポジトリ内および指定の出典にも該当資料がありません。段 (4) の手順・戻し方を確認する際、前提となる NVIDIA DKMS の経緯を追跡できません。

修正提案： 参照可能なファイルパス・URLを記載するか、必要な経緯と制約を本文に転記してください。重要度はレビュー基準 §1.10 の「存在しないファイル・セクションへの参照」に準じます。

全文と指定出典を照合し、上記以外に報告対象となる重大な矛盾・事実の不一致・抜けは見つかりませんでした。1.3〜1.5 の延期は今回の方針どおりと判断しています。ファイル変更はありません。

## 対応

- 指摘 1（高）: 段 (4) の表の参照（Claude の作業メモの名前で、リポジトリに無い）を消し、「段 (4) の前提」の項を足した。2026-12-18 に開発機で確かめた事実（6.17.0-35 の vmlinuz・initrd が残っていること、NVIDIA 620.73.04 の DKMS が 6.17.0-35 と 7.0.0-44 の両方にあること、bug-010 の DKMS 版 atlantic は 7.0.0-44 にだけあり 6.17.0-35 では in-tree の atlantic になること）と、bug-010 `investigation.md` 154 行の経緯を本文に書いた
