**高**

- [design.md:98](/home/sakagawa/git/SynchroCap/docs/issues/update-002-single-source-backlog/design.md:98) と [design.md:101](/home/sakagawa/git/SynchroCap/docs/issues/update-002-single-source-backlog/design.md:101) の完了手順だと、`update-002` 行を `Open` 表に残したまま `Status=Closed` に更新することになる。これは本案件の主目的である「Open 表から Closed 行を排除する」と矛盾し、反映後にまた `Open` 表へ Closed 行が混入する。
  - 現状の `update-002` は [docs/BACKLOG.md:7](/home/sakagawa/git/SynchroCap/docs/BACKLOG.md:7) にあり、設計書の §2.1 でも Open 表へ残す計画になっている。
  - 修正提案: 完了処理を「`update-002` を Open 表から削除し、Closed 表の先頭へ `Resolved=2026-07-28` で移動する」に変更する。`備考へ完了日を記載` ではなく、Closed 表の `Resolved` 列に日付を書く形に統一する。

**中 / 低**

- 致命的な問題は上記以外には見つけていない。
- 削除対象の `CLAUDE.md` 側情報について、設計ルール3項目と `feat-021` の撮影ガイド参照は保持計画あり。カメラキャリブレーション計画の依存関係・Board Settings 情報も各案件 README/design/CHANGELOG に残っており、致命的な情報喪失は確認していない。