# update-007-ptp4l-doc-examples 反映設計書

## 0. 前提

- 調査結果と判断の根拠は、案件の `README.md` を参照する。本設計書には、反映作業に必要な情報をすべて書く
- 行番号は反映前のファイル（コミット `4c76533` 時点。`README.md` は233行、`dev/tutorials/08_multi_cam_parallel/Readme.md` は696行）を基準とする。行番号は目安で、「変更前」の文字列との一致を正とする。各「変更前」は、対象ファイルの中で1回だけ現れることを確認済み
- 各節の「変更前」の範囲を、「変更後」の内容で丸ごと置き換える。「変更前」「変更後」は、外側の囲み（````）の内側がそのままファイルの内容である
- コード（`src/`, `tools/`, `tests/`）と、開発機の実際の設定（`/etc/ptp4l-gm.conf` など）は変更しない
- 反映作業は Claude Code 本体が行う。置換は機械的に適用できるので、Sonnet に委任する手間に見合わないため
- テスト: コード変更がないため、pytest も実機テストも行わない。代わりに、反映後のドキュメントの設定ファイル例が ptp4l で解析できることを §5 の手順で確認する

### 書き換えの方針

- ドキュメントの例を、開発機（aurora2）で動作を確認している構成に揃える
  - 設定ファイル: `/etc/ptp4l-gm.conf` の値をそのまま載せる。書式は「キー 値」（空白区切り）。インターフェース名だけ例の `enp3s0` にする
  - 起動コマンド: `-2` と `-s /var/run/ptp4l` を外し、`ptp4l -i <NIC> -f <設定ファイル> -m` にする
  - systemd ユニット: 開発機の `ptp4l-gm.service` / `phc2sys-gm.service` と同じ内容にする（root で動かす。`Group=ptp`・`RuntimeDirectory`・Capability 指定は入れない）。設定ファイルの場所は `/etc/ptp4l-gm.conf`
  - pmc: root 専用のソケットに対して使うので、チュートリアル全体の pmc コマンドに `sudo` を付ける（linuxptp 節に加え、`s06_rec4cams` 節の事前確認とトラブルシュート。§3.13・§3.14）。`ptp_sync_check.py` 節の「No `sudo` required」も、スクリプトの実際の動作（sudo なしで試し、だめなら sudo を使う）に合わせて直す（§3.12）
  - 外部 GM の Slave 構成: 設定例の `serverOnly 1` のままでは Slave になれないので、Goal & Prereqs の注記に `serverOnly 0`・`clientOnly 1` への切り替えを書く（§3.11）
- チュートリアルは英語、`README.md` は日本語で書く
- チュートリアルの「Permissions」節の本体（`groupadd`・udev ルールのコマンド）と「Optional capabilities」節は変えない。見出しと導入文だけを、root なしで動かす場合の任意手順という扱いに書き換える（§3.4）

## 1. 変更対象ファイルと変更方式の一覧

| ファイル | 変更方式 |
|---|---|
| `README.md` | 置換 1件（§2.1） |
| `dev/tutorials/08_multi_cam_parallel/Readme.md` | 置換 14件（§3.1〜§3.14） |
| `docs/BACKLOG.md` | 完了処理のみ（§6） |
| `docs/CHANGELOG.md` | 完了処理のみ（§6） |
| `docs/issues/update-007-ptp4l-doc-examples/README.md` | 完了処理のみ（§6） |

## 2. README.md

### 2.1 手順1の ptp4l 起動コマンドと設定（53〜69行目）

変更前:

````
```bash
sudo ptp4l -i enp3s0 -f /dev/stdin -2 -m -s /var/run/ptp4l <<'EOF'
[global]
time_stamping=hardware
network_transport=UDPv4
delay_mechanism=E2E
twoStepFlag=1
defaultDS.domainNumber=0
gmCapable=1
priority1=10
slaveOnly=0
[enp3s0]
logAnnounceInterval=1
logSyncInterval=-3
logMinDelayReqInterval=0
EOF
```
````

変更後:

````
```bash
sudo ptp4l -i enp3s0 -f /dev/stdin -m <<'EOF'
[global]
time_stamping          hardware
network_transport      UDPv4
delay_mechanism        E2E
twoStepFlag            1
domainNumber           0
gmCapable              1
priority1              1
priority2              1
clientOnly             0
clockClass             6
serverOnly             1
fault_reset_interval   4
tx_timestamp_timeout   200
[enp3s0]
logAnnounceInterval    1
logSyncInterval        0
logMinDelayReqInterval 0
EOF
```

> 設定ファイルは「キー 値」を空白で区切る書式です（`key=value` の書式は ptp4l が解析できず起動に失敗します）。`-s` は「Slave 専用モード」の指定なので付けません。`-2` は L2 通信を強制して `network_transport UDPv4` を上書きするので付けません。UNIX ソケットは既定で `/var/run/ptp4l` に作られます。設定値は開発機で動作を確認している構成です（`priority1 1` と `serverOnly 1` で PC を GM に保つ。`tx_timestamp_timeout 200` は送信タイムスタンプの取得が遅い NIC への対策）。
````

## 3. dev/tutorials/08_multi_cam_parallel/Readme.md

### 3.1 冒頭の注記（413行目）

変更前:

````
> Your app talks to `pmc` at **`/var/run/ptp4l`**. Make sure `ptp4l` creates its Unix socket there (use `-s /var/run/ptp4l` or the systemd unit below).
````

変更後:

````
> Your app talks to `pmc` at **`/var/run/ptp4l`**. This is ptp4l's default UNIX socket path (`uds_address`), so no option is needed. Do **not** pass `-s` to ptp4l: it means client-only (Slave-only) mode, not a socket path.
````

### 3.2 Quick test の Terminal 1（ptp4l）（436〜452行目）

変更前:

````
```bash
sudo ptp4l -i enp3s0 -f /dev/stdin -2 -m -s /var/run/ptp4l <<'EOF'
[global]
time_stamping=hardware
network_transport=UDPv4
delay_mechanism=E2E
twoStepFlag=1
defaultDS.domainNumber=0
gmCapable=1
priority1=10
slaveOnly=0
[enp3s0]
logAnnounceInterval=1
logSyncInterval=-3
logMinDelayReqInterval=0
EOF
```
````

変更後:

````
```bash
sudo ptp4l -i enp3s0 -f /dev/stdin -m <<'EOF'
[global]
time_stamping          hardware
network_transport      UDPv4
delay_mechanism        E2E
twoStepFlag            1
domainNumber           0
gmCapable              1
priority1              1
priority2              1
clientOnly             0
clockClass             6
serverOnly             1
fault_reset_interval   4
tx_timestamp_timeout   200
[enp3s0]
logAnnounceInterval    1
logSyncInterval        0
logMinDelayReqInterval 0
EOF
```

> linuxptp config syntax is `key value` (whitespace-separated); `key=value` fails with `could not parse line`. Do not add `-2` (forces L2 and overrides `network_transport UDPv4`) or `-s` (client-only mode). These values are the configuration verified on the development PC: `priority1 1` + `serverOnly 1` keep the PC as GM, and `tx_timestamp_timeout 200` gives NICs with slow TX timestamps (e.g., Aquantia/atlantic) enough time.
````

### 3.3 Quick test の Terminal 3（pmc）（464〜468行目）

変更前:

````
```bash
pmc -u -s /var/run/ptp4l 'GET CURRENT_DATA_SET'
pmc -u -s /var/run/ptp4l 'GET PORT_DATA_SET'
# Expect GM PC: stepsRemoved = 0
```
````

変更後:

````
```bash
sudo pmc -u -s /var/run/ptp4l 'GET CURRENT_DATA_SET'
sudo pmc -u -s /var/run/ptp4l 'GET PORT_DATA_SET'
# Expect GM PC: stepsRemoved = 0
```
````

### 3.4 Permissions 節の見出しと導入文（470〜472行目）

変更前:

````
## Permissions (first time setup)

Create a `ptp` group and udev rule for `/dev/ptp*`:
````

変更後:

````
## Permissions (optional — only if you run ptp4l/phc2sys without root)

The systemd units below run as root, so this step is not needed for them. If you run `ptp4l`/`phc2sys` without root, create a `ptp` group and udev rule for `/dev/ptp*`:
````

### 3.5 ptp4l の systemd ユニット例（483〜504行目）

変更前:

````
`/etc/systemd/system/ptp4l.service`:

```ini
[Unit]
Description=linuxptp ptp4l
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
Group=ptp
RuntimeDirectory=ptp4l
RuntimeDirectoryMode=0775
ExecStart=/usr/sbin/ptp4l -f /etc/linuxptp/ptp4l-gm.conf -i enp3s0 -2 -m -s /var/run/ptp4l
CapabilityBoundingSet=CAP_NET_RAW CAP_NET_ADMIN
AmbientCapabilities=CAP_NET_RAW CAP_NET_ADMIN
Restart=on-failure

[Install]
WantedBy=multi-user.target
```
````

変更後:

````
`/etc/systemd/system/ptp4l-gm.service`:

```ini
[Unit]
Description=PTP4L Grandmaster on enp3s0
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/sbin/ptp4l -i enp3s0 -f /etc/ptp4l-gm.conf -m
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

> Runs as root (no `User=`/`Group=`). Do not add `RuntimeDirectory=ptp4l`: it creates `/run/ptp4l` as a directory, which collides with ptp4l's default socket path `/var/run/ptp4l` (= `/run/ptp4l`). Do not pass `-s` or `-2` (see Quick test).
````

### 3.6 GM の設定ファイル例（506〜522行目）

変更前:

````
`/etc/linuxptp/ptp4l-gm.conf` (GM):

```ini
[global]
time_stamping=hardware
network_transport=UDPv4
delay_mechanism=E2E
twoStepFlag=1
defaultDS.domainNumber=0
gmCapable=1
priority1=10
slaveOnly=0
[enp3s0]
logAnnounceInterval=1
logSyncInterval=-3
logMinDelayReqInterval=0
```
````

変更後:

````
`/etc/ptp4l-gm.conf` (GM):

```ini
[global]
time_stamping          hardware
network_transport      UDPv4
delay_mechanism        E2E
twoStepFlag            1
domainNumber           0
gmCapable              1
priority1              1
priority2              1
clientOnly             0
clockClass             6
serverOnly             1
fault_reset_interval   4
tx_timestamp_timeout   200
[enp3s0]
logAnnounceInterval    1
logSyncInterval        0
logMinDelayReqInterval 0
```
````

### 3.7 phc2sys の systemd ユニット例（524〜543行目）

変更前:

````
`/etc/systemd/system/phc2sys.service` (PC as GM with an NTP-synchronized system clock; for a Slave to an external GM, see **Goal & Prereqs**):

```ini
[Unit]
Description=linuxptp phc2sys
After=ptp4l.service
Requires=ptp4l.service

[Service]
Type=simple
User=root
Group=ptp
ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
CapabilityBoundingSet=CAP_SYS_TIME
AmbientCapabilities=CAP_SYS_TIME
Restart=on-failure

[Install]
WantedBy=multi-user.target
```
````

変更後:

````
`/etc/systemd/system/phc2sys-gm.service` (PC as GM with an NTP-synchronized system clock; for a Slave to an external GM, see **Goal & Prereqs**):

```ini
[Unit]
Description=PHC2SYS clock sync for PTP Grandmaster
After=ptp4l-gm.service
Requires=ptp4l-gm.service

[Service]
Type=simple
ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```
````

### 3.8 Enable のコマンド（549行目）

変更前:

````
sudo systemctl enable --now ptp4l phc2sys
````

変更後:

````
sudo systemctl enable --now ptp4l-gm phc2sys-gm
````

### 3.9 pmc cheatsheet（559〜566行目）

変更前:

````
## pmc cheatsheet (use the same socket path)

```bash
pmc -u -s /var/run/ptp4l 'GET CURRENT_DATA_SET'       # GM/Slave, stepsRemoved, etc.
pmc -u -s /var/run/ptp4l 'GET PORT_DATA_SET'          # per-port state
pmc -u -s /var/run/ptp4l 'GET TIME_PROPERTIES_DATA_SET'
pmc -u -s /var/run/ptp4l 'GET DEFAULT_DATA_SET'
```
````

変更後:

````
## pmc cheatsheet (use the same socket path)

```bash
sudo pmc -u -s /var/run/ptp4l 'GET CURRENT_DATA_SET'       # GM/Slave, stepsRemoved, etc.
sudo pmc -u -s /var/run/ptp4l 'GET PORT_DATA_SET'          # per-port state
sudo pmc -u -s /var/run/ptp4l 'GET TIME_PROPERTIES_DATA_SET'
sudo pmc -u -s /var/run/ptp4l 'GET DEFAULT_DATA_SET'
```

> With the root systemd units above, `/var/run/ptp4l` is root-only (`srw-rw---- root root`), so use `sudo`. SynchroCap itself asks for the sudo password when it needs `pmc` (`ptp_sync_check.ensure_pmc_access()`).
````

### 3.10 Troubleshooting の pmc 権限エラー（570行目）

変更前:

````
* **`pmc: connect: Permission denied`** → Ensure `ptp4l` runs with `Group=ptp`, `RuntimeDirectoryMode=0775`, user in `ptp` group.
````

変更後:

````
* **`pmc` fails with `Permission denied`** → With the root systemd units above, the ptp4l socket is root-only; run `pmc` with `sudo` (SynchroCap prompts for the sudo password when needed).
````

### 3.11 Goal & Prereqs の外部 GM 向けの注記（419行目）

変更前:

````
  * If the PC is a **Slave to an external GM**, `ptp4l` already steers the PHC, so reverse the direction (`phc2sys -s <iface> -c CLOCK_REALTIME`) and stop NTP time sync on the PC (e.g., `sudo timedatectl set-ntp false`); otherwise NTP and `phc2sys` would both steer the system clock.
````

変更後:

````
  * If the PC is a **Slave to an external GM**, the ptp4l config below must be switched too: set `serverOnly 0` and `clientOnly 1` (with `serverOnly 1` the port never leaves the MASTER role, so it cannot sync to an external GM). Then `ptp4l` steers the PHC, so reverse the `phc2sys` direction (`phc2sys -s <iface> -c CLOCK_REALTIME`) and stop NTP time sync on the PC (e.g., `sudo timedatectl set-ntp false`); otherwise NTP and `phc2sys` would both steer the system clock.
````

### 3.12 ptp_sync_check.py の Requirements（sudo の説明）（11行目）

変更前:

````
* No `sudo` required (script uses `pmc -u` over UDS)
````

変更後:

````
* `sudo` may be required: the script first runs `pmc -u` over UDS without `sudo`; if the ptp4l socket is root-only (as with the root systemd units in the linuxptp section below), it asks for the sudo password (`sudo -v`) and runs `pmc` via `sudo`
````

### 3.13 s06_rec4cams の事前確認の pmc（243行目）

変更前:

````
    pmc -u -b 0 -d 0 'GET CURRENT_DATA_SET'
````

変更後:

````
    sudo pmc -u -b 0 -d 0 'GET CURRENT_DATA_SET'
````

### 3.14 s06_rec4cams の Troubleshooting の pmc（396行目）

変更前:

````
  * `pmc -u -b 0 -d 0 'GET CURRENT_DATA_SET'` and inspect `stepsRemoved` and port states.
````

変更後:

````
  * `sudo pmc -u -b 0 -d 0 'GET CURRENT_DATA_SET'` and inspect `stepsRemoved` and port states.
````

## 4. 変更しない箇所（確認のための一覧）

- `README.md`: 「ptp4lをGrandmasterモードで起動:」の見出し、`ethtool -T` の手順、phc2sys の手順（update-006 で修正済み）、「本番運用では systemd サービスとして登録することを推奨します。…」の注記
- チュートリアル: Goal & Prereqs（§3.11 の注記以外）、Install、Quick test の Terminal 2（phc2sys、update-006 で修正済み）、Permissions 節のコマンドブロック、Optional capabilities 節、linuxptp 節の Troubleshooting の §3.10 以外の項目、`s06_rec4cams` 節の Troubleshooting の §3.14 以外の記述、`ptp_sync_check.py` 節の §3.12 以外の記述

## 5. 反映後の確認

1. `git diff` で、変更が §2〜§3 の内容だけであることを確認する
2. 新しい設定ファイル例が ptp4l で解析できることを確認する。次の手順で、ソケットをスクラッチパッドに向け、一般ユーザーで解析だけを試す（動いている ptp4l には影響しない）
   1. チュートリアルの §3.6 の設定ブロックの中身を一時ファイルに書き出す
   2. `[enp3s0]` を `[lo]` に置き換え、`[global]` の直後に `uds_address <一時ディレクトリ>/u.sock` と `uds_ro_address <一時ディレクトリ>/ur.sock` を加える
   3. `timeout 3 ptp4l -f <一時ファイル> -i lo -S -m` を実行する
   4. 出力に `could not parse line`・`unknown option`・`deprecated` が含まれないことを確認する（`bind failed: Permission denied` などの権限エラーは、一般ユーザーで動かすため出てよい）
3. チュートリアル全体で `pmc` を含む行を検索し、コマンドとして実行する行（コードブロック内の行と、箇条書き中のコマンド例）がすべて `sudo pmc` になっていることを確認する。`ptp_sync_check.py` の説明（`pmc -u` を sudo なしで試す、という記述）はこの対象外
4. 旧い記述が残っていないことを確認する: `README.md` とチュートリアルを対象に、`-2 -m -s`、`defaultDS.`、`slaveOnly`、`/etc/linuxptp/ptp4l-gm.conf` で検索し、ヒットしないこと。`RuntimeDirectory` は、§3.5 で追加する注意書き（「Do not add `RuntimeDirectory=ptp4l`」）の1件だけがヒットすること

## 6. 完了処理

人レビューを通過し、§2〜§3 を反映して §5 の確認が済んだ後に行う。`{完了日}` は完了処理をする日の日付を `YYYY-MM-DD` で書く。

1. `docs/BACKLOG.md`: Open 表の update-007 行を削除し、Closed 表の先頭に次の行を追加する

   ```
   | [update-007](issues/update-007-ptp4l-doc-examples/) | Update | ptp4l の起動コマンドと設定例を実構成に合わせて修正 | {完了日} |
   ```

2. `docs/CHANGELOG.md`: `## [Unreleased]` の `### Changed` の先頭に次を追加する

   ```
   - [update-007](issues/update-007-ptp4l-doc-examples/) ptp4l の起動コマンドと設定例を実構成に合わせて修正（ドキュメントのみ、コード変更なし）
     - `README.md`・`dev/tutorials/08_multi_cam_parallel/Readme.md`: ptp4l の起動コマンドから `-2`（L2 強制）と `-s`（Slave 専用モード）を削除。設定ファイル例を ptp4l 4.0 で解析できる「キー 値」書式にし、値を開発機で動作確認済みの構成（`priority1 1`、`serverOnly 1`、`logSyncInterval 0`、`tx_timestamp_timeout 200` など）に変更
     - チュートリアル: systemd ユニット例を `ptp4l-gm.service` / `phc2sys-gm.service`（root 実行、設定ファイル `/etc/ptp4l-gm.conf`）に変更し、ソケットとぶつかる `RuntimeDirectory=ptp4l` を削除。pmc の例に `sudo` を付け（`s06_rec4cams` 節を含む）、`ptp_sync_check.py` 節の「No `sudo` required」を実際の動作に合わせて修正。Permissions 節を root なしで動かす場合の任意手順とした。外部 GM の Slave 構成では `serverOnly 0`・`clientOnly 1` に切り替えることを Goal & Prereqs に注記
   ```

3. 案件の `README.md`: 「**ステータス**: Review」を「**ステータス**: Closed（{完了日}）」に更新する
4. ファイルの追加・削除はないので、`CLAUDE.md` のディレクトリ構成は更新しない
