**再レビュー結果**

前回指摘のうち、セットアップ手順の重複・壊れた `pip install imagingcontrol4>=1.2.0` 指示は解消されています（[design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-004-readme-refresh/design.md:34)）。

**高: 係数順序の README 案は直ったが、CHANGELOG との矛盾を意図的に残している**
[design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-004-readme-refresh/design.md:110) の README 反映案は OpenCV 順 `k1,k2,p1,p2,k3,k4,k5,k6` に修正され、実装とは一致しました。ただし [design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-004-readme-refresh/design.md:112) で、同じ事実について誤った CHANGELOG 記載を「修正しない」としています。実際に [CHANGELOG.md](/home/sakagawa/git/SynchroCap/docs/CHANGELOG.md:55) は `k1〜k6,p1,p2` のままで、更新後 README と矛盾します。

これは今回のレビュー観点 `(3) README.md が実コード・CLAUDE.md・CHANGELOG と矛盾しないか` を満たしません。

修正提案: どちらかに寄せるべきです。

- 推奨: `docs/CHANGELOG.md` の feat-022 行も `k1,k2,p1,p2,k3,k4,k5,k6` に訂正する手順を design.md に追加する
- 変更範囲を README に限定したい場合: README 側では係数順序を書かず、`Wide-Angle: Rational 8係数` に留める

中/低の致命的でない指摘は省略しました。