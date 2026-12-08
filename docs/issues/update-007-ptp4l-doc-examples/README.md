# update-007-ptp4l-doc-examples

## 概要

README.md とチュートリアルに載っている ptp4l の起動コマンドと設定ファイルの例が、そのままでは動かない。PC を GM にするつもりが Slave 専用になる、設定ファイルを解析できない、などの誤りがある。実運用で動作を確認している開発機（aurora2）の構成に合わせて、例を書き直す案件。

- **反映先**: `README.md`（ルート）、`dev/tutorials/08_multi_cam_parallel/Readme.md`
- **ステータス**: Closed（2026-12-08）
- **種別**: Update（運用ドキュメントの改訂。コード変更なし）
- **起票日**: 2026-12-08
- **起票のきっかけ**: 2026-12-08 の整合性チェック（update-006 README の「スコープ外」）で見つかった ptp4l 設定値の差異を調査した結果

## 調査結果

### 1. 開発機（aurora2）の実構成は正しく動いている（2026-12-08 確認）

- linuxptp 4.0-1ubuntu1.1。サービス `ptp4l-gm.service` と `phc2sys-gm.service` は、10:16 の起動以降ずっと動いている
- `/etc/systemd/system/ptp4l-gm.service`: `ExecStart=/usr/sbin/ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`（User / Group の指定なし、つまり root で動く。`Restart=on-failure`、`RestartSec=5`）
- `/etc/systemd/system/phc2sys-gm.service`: `ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`（`After=` と `Requires=ptp4l-gm.service`）
- `/etc/ptp4l-gm.conf`（2026-02-18 作成）:
  ```
  [global]
  time_stamping hardware / network_transport UDPv4 / delay_mechanism E2E / twoStepFlag 1 / domainNumber 0
  gmCapable 1 / priority1 1 / priority2 1 / clientOnly 0 / clockClass 6 / serverOnly 1
  fault_reset_interval 4 / tx_timestamp_timeout 200
  [enp7s0]
  logAnnounceInterval 1 / logSyncInterval 0 / logMinDelayReqInterval 0
  ```
  （実ファイルは1行に1項目、キーと値は空白で区切る）
- 動作の確認:
  - pmc（読み取り専用ソケット `/var/run/ptp4lro`）で、`portState MASTER`、`stepsRemoved 0`、grandmasterIdentity が自分自身であることを確認した
  - 起動直後に、The Imaging Source 製カメラ（`000748.fffe.14c0fd`）の Announce を UDPv4 で受信した。そのうえで PC が GM を引き継いだ（ptp4l のログ）。カメラは UDPv4 と domain 0 で通信している
  - PTP がこの構成のまま、feat-024 の実機テスト（2026-07）で全カメラの Slave 化を確認している
- 設定値ごとの判定:
  - すべての値に問題はない
  - `clockClass 6` は「外部の基準に同期している」という宣言だが、実際の公開値は `timeTraceable 0`・`timeSource 0xa0`（内部発振器）で、表記の上では矛盾する。カメラは `priority1` を先に比べるので、GM の選択には影響しない
  - `tx_timestamp_timeout 200` は、このPCの NIC（Aquantia、ドライバ atlantic）の送信タイムスタンプが遅いことへの対策として必要
- ソケットの権限:
  - `/var/run/ptp4l` は `srw-rw---- root root`。一般ユーザーの pmc は使えない（`bind failed: Permission denied`）
  - アプリは `ptp_sync_check.ensure_pmc_access()` で sudo を使って対応している
  - `/var/run/ptp4lro`（読み取り専用、`srw-rw-rw-`）もある

### 2. ドキュメントの例の誤り

| # | 場所 | 誤り | 確認方法 |
|---|---|---|---|
| E1 | README.md 54行目、チュートリアル 437行目・495行目 | `-s /var/run/ptp4l`: ptp4l の `-s` は「client only synchronization mode」（Slave 専用）。PC を GM にする手順なのに Slave 専用になる。ソケットの場所を指定する手段ではない（場所は設定ファイルの `uds_address` で指定し、既定値は `/var/run/ptp4l`） | `ptp4l -h`、`man ptp4l` |
| E2 | 同上 | `-2`: L2（IEEE 802.3）で通信させる。設定ファイルの `network_transport=UDPv4` を上書きする。カメラは UDPv4 で通信している | `ptp4l -h`、実機のログ |
| E3 | README.md 55〜67行目、チュートリアル 438〜450行目・508〜521行目 | 設定ファイルが `key=value` の書式で書かれている。ptp4l 4.0 は `could not parse line 4 in global section` で起動に失敗する | スクラッチパッドで解析だけを試した |
| E4 | 同上 | `defaultDS.domainNumber` は存在しないキー（`unknown option`）。正しくは `domainNumber` | 同上 |
| E5 | 同上 | `slaveOnly` は非推奨のキー（`option slaveOnly is deprecated, please use clientOnly instead`） | 同上 |
| E6 | チュートリアル 483〜502行目（ptp4l の systemd ユニット例） | `RuntimeDirectory=ptp4l` は `/run/ptp4l` をディレクトリとして作る。ptp4l の既定のソケット `/var/run/ptp4l`（= `/run/ptp4l`）とパスがぶつかり、ソケットを作れない | 開発機で `/run/ptp4l` がソケットのファイルであることを `ls -ld` で確認 |
| E7 | チュートリアル 413行目 | 「`-s /var/run/ptp4l` でソケットを作らせよ」という注記（E1 と同じ誤り） | — |
| E8 | チュートリアル 465〜466行目・562〜565行目 | `pmc` を sudo なしで実行しているが、ソケットは root 専用なので失敗する（systemd ユニット例を root 実行に揃えた場合） | 開発機で一般ユーザーの pmc が失敗することを確認 |
| E9 | チュートリアル 570行目（トラブルシュート） | pmc の権限エラーへの対処が `Group=ptp`・`RuntimeDirectoryMode=0775` になっている（E6 の構成が前提） | — |

- 値の差: ドキュメントは `priority1=10`・`logSyncInterval=-3`、実構成は `1`・`0`。書式を直せばどちらでも動くが、動作を確認しているのは実構成の値である
- 設定ファイルの場所: ドキュメントは `/etc/linuxptp/ptp4l-gm.conf`、実構成は `/etc/ptp4l-gm.conf`。ユニット名も、ドキュメントは `ptp4l` / `phc2sys`、実構成は `ptp4l-gm` / `phc2sys-gm`

## 取り込み範囲の判断

- ドキュメントの例を、実構成（動作確認済み）に合わせて書き直す
  - 設定ファイル: 実構成の値をそのまま載せる（`clockClass 6` と `gmCapable 1` も含める）。動作を確認している構成と一致させ、値の検証をやり直さなくて済むようにするため
  - systemd ユニット: 実構成の `ptp4l-gm.service` / `phc2sys-gm.service` と設定ファイルの場所 `/etc/ptp4l-gm.conf` に揃える（root で動かし、`Group=ptp` と `RuntimeDirectory` は使わない）
  - コマンド: `-2` と `-s /var/run/ptp4l` を外す
  - pmc の例: `sudo` を付ける。対象は linuxptp 節に加え、`s06_rec4cams` 節の事前確認（243行目）とトラブルシュート（396行目）も含む（codex-01 の指摘で追加）
  - `ptp_sync_check.py` 節の「No `sudo` required」（11行目）を、スクリプトの実際の動作（sudo なしで pmc を試し、ソケットが root 専用なら `sudo -v` で認証して sudo で実行する）に合わせて直す（codex-01 の指摘で追加）
  - Goal & Prereqs の外部 GM 向けの注記に、ptp4l の設定も `serverOnly 0`・`clientOnly 1` に切り替える必要があることを書く。設定例の `serverOnly 1` のままでは Slave になれないため（codex-01 の指摘で追加）
- NIC 名の例（`enp3s0`）は変えない
- チュートリアルの「Permissions (first time setup)」節（`ptp` グループと udev ルール）は、root で動かす構成では不要になる。消さずに「root なしで動かす場合だけ必要」という扱いに書き換える
- スコープ外（別案件で扱う）:
  - 開発機の設定そのものの変更（`clockClass` を既定値の 248 にするなど）
  - アプリの pmc 呼び出し方式の変更（sudo の代わりに読み取り専用ソケット `/var/run/ptp4lro` を使う、など）。コード変更になるため
  - NIC の PHC が約 4.29 秒（2³² ns）飛ぶ現象（2026-12-08 の調査で見つかった。bug 案件として別途扱う）
