# Codex レビュー 01

- 日付: 2026-12-08
- 対象: `docs/issues/update-006-phc2sys-direction/README.md`, `docs/issues/update-006-phc2sys-direction/design.md`
- ストリーム: `rev-sc-update-006`
- フェーズ: 反復（初回）
- 指摘数: 高 0 / 中 1 / 低 0
- トークン実測: total 163,852（input 162,422 うち cached 123,264、output 1,430 うち reasoning 389）
- rollout: `~/.codex/sessions/2026/12/08/rollout-2026-12-08T11-22-39-01a25375-d039-7f70-8eaf-03d5fbd5bb0c.jsonl`

## Codex の回答

[AGENTS.md適用]

重要度「中」1件です。

- 外部 GM に追従する構成と、同期方向を統一する方針が両立していません（観点1・3）。
  design.md:14 はシステム時計 → PHC に統一しますが、反映先のチュートリアル:417 には「PC が外部 GM の Slave になる構成」も対象として残ります。その構成では ptp4l が PHC を外部 GM に合わせるため、新しい phc2sys と同じ PHC を同時に制御します。linuxptp 公式説明 (https://www.linuxptp.org/documentation/phc2sys/) でも、ptp4l が同期する PHC を基準にする構成が説明されています。
  修正案: 今回の手順を「NTP 同期した PC が GM になる構成」に限定し、チュートリアルの Goal、systemd 手順、トラブルシュートにも適用条件を明記する変更を計画に追加してください。外部 GM 構成を残す場合は、その構成には今回の固定方向を適用しないことを明示してください。

それ以外では、置換対象・変更文字列・完了処理は具体化されています。既存情報の重大な喪失は見つかりませんでした。

## Claude Code の対応方針

- 中1件: 対応する。指摘は妥当（外部 GM の Slave 構成では ptp4l が PHC を制御するため、システム時計 → PHC の phc2sys と競合する）
  - 方針の適用範囲を「NTP 同期した PC が GM になる構成」に限定する
  - チュートリアルの Goal（417行目）に、外部 GM の Slave 構成では向きが逆（PHC → システム時計）になり、NTP を止める必要があることを追記する
  - systemd ユニット例・トラブルシュートにも「PC が GM の場合」の条件を明記する
  - ルートの `README.md` は「PCをPTP Grandmasterとして設定します」と GM 構成に限定済みなので、注記の文言に GM 構成の前提を加えるだけにする
