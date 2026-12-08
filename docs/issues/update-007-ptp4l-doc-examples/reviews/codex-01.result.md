# Codex レビュー 01

- 日付: 2026-12-08
- 対象: `docs/issues/update-007-ptp4l-doc-examples/README.md`, `docs/issues/update-007-ptp4l-doc-examples/design.md`
- ストリーム: `rev-sc-update-007`
- フェーズ: 反復（初回）
- 指摘数: 高 0 / 中 2 / 低 0
- トークン実測: total 219,938（input 218,086 うち cached 146,688、output 1,852 うち reasoning 190）
- rollout: `~/.codex/sessions/2026/12/08/rollout-2026-12-08T12-42-10-01a253be-9c7a-7392-820c-454d7414c2db.jsonl`

## Codex の回答

[AGENTS.md適用]

修正が必要な問題は2件です。

1. 【中】外部GMのSlave構成への切替手順が成立しなくなる（観点1・3）
   design.md:290 で serverOnly 1 を追加する一方、§4では既存の「Goal & Prereqs」を変更対象外としています。そこには、外部GMに同期する場合は phc2sys の向きを逆にしてNTPを止める手順が残ります。しかし serverOnly 1 はSlaveへの遷移を禁止するため、その手順だけでは外部GMに同期できません（公式仕様 (https://www.linuxptp.org/documentation/ptp4l/)）。
   修正案: 外部GM構成では ptp4l の設定も切り替える必要があることを明記し、serverOnly 0・clientOnly 1 などの具体的な設定を置換計画に追加してください。

2. 【中】pmcの権限修正が一部に限定され、実行できない確認手順が残る（観点1・3）
   design.md:18 はpmcにsudoを付ける方針ですが、置換後もチュートリアルの現行243行目・396行目にはsudoなしのpmcコマンドが残ります。また11行目の「No sudo required」も残り、root専用ソケットを使う新しい構成と矛盾します。読者は掲載された事前確認・障害調査の手順で権限エラーになります。
   修正案: この3箇所も置換対象に追加し、§5の確認項目に、文書全体のpmcコマンドと権限説明の整合確認を加えてください。

11件の置換元は、現行ファイルに各1回一致しました。観点2（情報の喪失）について、重大な欠落は見つかりませんでした。ファイルは変更していません。

## Claude Code の対応方針

- 中1（外部 GM 構成）: 対応する。design.md に §3.11 を追加し、Goal & Prereqs の外部 GM 向けの注記に `serverOnly 0`・`clientOnly 1` への切り替えを書く。§4 の「変更しない箇所」も合わせて直した
- 中2（pmc の権限）: 対応する。§3.12（11行目「No `sudo` required」を、`ptp_sync_check.py` の実際の動作 = sudo なしで試し、だめなら `sudo -v` で認証して sudo で実行、に合わせる）、§3.13（243行目）、§3.14（396行目）を追加した。§5 にチュートリアル全体の pmc コマンドの確認を加えた
- 案件 README の取り込み範囲と、完了処理の CHANGELOG の文面も更新した
