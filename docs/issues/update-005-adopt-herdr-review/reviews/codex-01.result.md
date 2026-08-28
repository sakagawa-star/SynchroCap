# codex-01 レビュー結果

- **日付**: 2026-08-28
- **対象**: `docs/issues/update-005-adopt-herdr-review/README.md`, `docs/issues/update-005-adopt-herdr-review/design.md`
- **ストリーム名**: `rev-sc-update-005`
- **フェーズ**: 反復1回目（初回レビュー。`/new` なし）
- **指摘数**: 高 0 / 中 2 / 低 0
- **トークン実測**: total 184,963（input 180,378 / cached input 131,840 / output 4,585 / reasoning 3,402）
- **rollout jsonl**: `~/.codex/sessions/2026/08/28/rollout-2026-08-28T09-37-29-01a045cc-de67-7c53-9bc0-9dd1021acbfa.jsonl`
- **マーカー**: [AGENTS.md適用] あり

## Codex の指摘（原文整形）

高: 指摘なし。

中:

1. **design.md §2（HERDR_SETUP.md の反映コマンド）**: 固定した反映元コミットを掲げつつ、`cp` では作業ツリー HEAD をコピーする。将来テンプレートが進むと、レビュー済みの 19e4977 と異なる未検証内容を取り込める。`git show 19e4977:template/docs/HERDR_SETUP.md` を用いるか、本文を設計書に固定すること。

2. **design.md §6（完了処理）**: CHANGELOG の追記位置・見出し・文面、および案件 README のステータス置換元／置換後表記が未指定。設計書だけでは完了処理を一意に実施できない。CHANGELOG.md の Unreleased > Changed に入れる具体的な Markdown と、README のステータス行の完全置換（完了日プレースホルダ付き）を明記すること。

補足（Codex 所見）: 旧 codex exec 手順・full.log 専用 ignore の削除については、必要な履歴は過去案件と CHANGELOG に残り、新方式側へ必要な bwrap 参照も維持されるため、重大な情報喪失・参照切れは確認されなかった。

## Claude Code の対応方針

- 指摘1: §2 のコマンドを `git -C /home/sakagawa/git/DEV_TEMPLATE show {固定コミット}:template/docs/HERDR_SETUP.md > docs/HERDR_SETUP.md` に変更（対応済み）
- 指摘2: §6 に CHANGELOG の挿入位置（`## [Unreleased]` > `### Changed` の先頭）と追記 Markdown 全文、README ステータス行の置換元/置換後の完全表記を明記（対応済み）
- 2件とも反映後、同一会話で解消確認の再レビューを依頼する
