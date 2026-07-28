# update-003-doc-update-flow

## 概要

運用ドキュメントの改訂を扱う「ドキュメント更新フロー（update-XXX 案件）」を `CLAUDE.md` に明文化する案件。update-001・update-002 で実際に運用したフローを一般化し、恒久ルールとして定着させる。

- **反映先**: `CLAUDE.md`
- **ステータス**: Closed（2026-07-28）
- **種別**: Update（運用ルールの新設）
- **注記**: 本案件自体が、明文化しようとしているフローを自己適用して進める（README＝調査、design.md＝反映設計、Codex レビュー収束 → 人レビュー → 反映）

## 背景・調査結果

- update-001（DEV_TEMPLATE 取り込み）の設計時に「update フローの明文化は2回目の update 案件が発生した時点で検討する」と判断を保留した（`docs/issues/update-001-adopt-dev-template/design.md` §5）
- update-002（BACKLOG 一本化）で2回目が発生し、明文化の条件が成立した
- ユーザーから明文化の要望があり、叩き台（フロー7ステップ＋適用範囲＋運用メモ）を提示して方向性の合意を得た。配置は CLAUDE.md 内（不具合修正フローの直後）、反映実施者は「本体が原則」とする
- 参考にした実績・先行例:
  - update-001 / update-002 の実運用（README＝調査、design.md＝反映設計、レビュー観点3点、`git diff` 検証、BACKLOG の表移動による完了処理）
  - DEV_TEMPLATE 側の「テンプレート改訂フロー（update-XXX 案件）」（`~/git/DEV_TEMPLATE/CLAUDE.md`。方向は逆＝テンプレートへの反映だが、構成は同型）

## 明文化する内容（叩き台の要点）

1. **適用範囲**: 運用ドキュメント（CLAUDE.md、docs/ 直下の基準書・BACKLOG・CHANGELOG、.gitignore 等）の改訂。コード変更は含まず、必要と判明したら中断して feat/bug へ起票し直す。個別機能ドキュメントの修正は元案件側で扱う
2. **フロー7ステップ**: 案件作成 → 調査（README.md、反映先は編集しない）→ 設計・保存（design.md、自己完結・完了処理込み）→ レビュー（Codex→人、観点3点明示）→ 反映（design.md 厳密準拠、本体実施が原則、git diff 検証）→ 完了（BACKLOG 表移動・CHANGELOG）→ テスト不要の明記
3. **運用メモ**: 汎用改善の DEV_TEMPLATE への還元検討、.gitignore の `add -f` 注意

## 設計上の判断（ユーザー合意済み）

- **配置**: CLAUDE.md の「不具合修正フロー（bug-XXX 案件）」の直後（フロー本文を CLAUDE.md に置く現行構成と揃える。別ファイル切り出し案は不採用）
- **反映の実施者**: Claude Code 本体が原則（転記・削除中心で Sonnet 委任のオーバーヘッドに見合わない。大量の機械的変更では委任可、どちらかを design.md に明記）。feat/bug と揃えて常時委任とする案は不採用
- **要求仕様書は作らない**: README.md（調査）+ design.md（反映設計）の2点で代替（update-001・002 の実績どおり）

## Codex レビュー

`reviews/` に結果を保存する（レビュー対象: 本 README.md と design.md）。
