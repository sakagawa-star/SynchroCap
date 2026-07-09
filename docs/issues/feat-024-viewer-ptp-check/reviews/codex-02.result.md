**再レビュー結果**

高: なし  
中: 1件  
低: なし

前回指摘のうち、部分取得失敗でサマリーが false OK になる問題は、FR-008 と設計 1.4.8 により解消されています。録画側との `PtpStatus` フォールバック不一致も、`PtpStatus → GevIEEE1588Status` に揃えられており解消されています。

**中: FR-008 の全滅ケースだけ要件内で矛盾している**

[requirements.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/requirements.md:99) では「取得失敗カメラが1台以上ある場合、サマリー判定をNGにし、失敗台数を表示する」としている一方、[requirements.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/requirements.md:101) と [design.md](/home/sakagawa/git/SynchroCap/docs/issues/feat-024-viewer-ptp-check/design.md:147) では、取得成功0台なら `failed_count` に関わらず既存の `"No cameras connected"` 経路に流す、としている。

これだと「割り当て済みカメラが全台 unreachable」の境界条件で、失敗台数を表示するのか、既存メッセージだけにするのか実装者が判断に迷う。false OK にはならないが、FR-008 のMust要件としては境界条件が閉じていない。

修正提案: どちらかに統一する。

推奨は、割り当て済みが1台以上かつ取得成功0台なら、テーブル空のままでもサマリーを `All Settings Match: NG (N camera(s) unreachable)` にし、メッセージを `"No assigned cameras reachable."` 相当にする。あわせてFR-008の受け入れ基準に「2台割り当て・2台切断」ケースを追加する。

既存動作維持を優先するなら、FR-008の概要を「取得成功が1台以上ある部分失敗時のみ失敗台数を表示」に狭め、全滅時は失敗台数を表示しない仕様だと明記する必要があります。