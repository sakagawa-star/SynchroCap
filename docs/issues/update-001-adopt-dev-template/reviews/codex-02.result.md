**再レビュー結果**

前回指摘のうち、セクション再編の矛盾と `BACKLOG.md` の重複追加リスクは解消されています。`investigation.md` 対象保持も設計に追加されています。

**中**
- [design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-001-adopt-dev-template/design.md:14) と [design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-001-adopt-dev-template/design.md:24) がまだ `docs/REVIEW_CRITERIA.md` を「テンプレート版で全置換」「そのままコピーして置き換える」と説明しています。一方で [design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-001-adopt-dev-template/design.md:28) では必須の後処理として `investigation.md` 対象行の復元を指示しています。実施手順 [design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-001-adopt-dev-template/design.md:143) も「コピーして置き換える」だけなので、実施者が後処理を落とす余地が残っています。
  - 修正提案: 一覧の変更方式を「テンプレート版で置換後、`investigation.md` 対象行を復元」に変更する。§2 の見出しと説明も「全置換する3ファイル」ではなく「置換する3ファイル（REVIEW_CRITERIA は後処理あり）」に直す。§6 手順1にも「§2 の後処理を含む」と明記する。

**高**
- なし。

**低**
- なし。

コード変更案件ではないため、テストは実行していません。