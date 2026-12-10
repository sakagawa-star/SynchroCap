# bug-010: 調査・修正計画

## イテレーション1 (2026-12-08)

本案件はアプリ（`src/`）のコードではなく、開発機の PTP グランドマスター NIC のカーネルドライバ（atlantic）の不具合を扱う。
修正はリポジトリに DKMS パッケージ（パッチと手順）を追加し、開発機のドライバを入れ替えることで行う。アプリのコードは変更しない。

## 1.1 不具合の特定

### 対応する要求ID

- `docs/requirements.md` §2.1 PTP 構成:
  > - PC が PTP グランドマスター
  > - カメラが PTP Slave
  > - 録画開始は Action Scheduler（Action0）で制御する
- グランドマスターの時計（NIC の PHC）は、カメラの時刻の基準であり、Action Scheduler の発火時刻の基準でもある。
  PHC が約 4.29 秒飛ぶと、グランドマスターとして配る時刻がその間だけ正しくなくなり、§2.1 の前提が崩れる

### 対応する設計セクション

- `README.md`「PTP」の手順（ptp4l を GM として起動し、`phc2sys -s CLOCK_REALTIME -c <NIC> -O 0 -w` でシステム時計 → PHC の向きに同期する。update-006 / update-007 で実構成に合わせた）
- `docs/TECH_STACK.md` の ptp4l / phc2sys の行
- アプリの機能設計書（`docs/feature_design.md`）には、GM 側の時計の扱いの記述は無い。本不具合はアプリの設計の範囲外（OS・ドライバ層）である

### 現在の動作

再現手順と環境は `README.md`（本案件フォルダ）を参照。要約:

1. 開発機（aurora2）で `ptp4l-gm.service`（`ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`）と
   `phc2sys-gm.service`（`phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`）が動いている
2. phc2sys は毎秒 PHC の周波数を調整する（`clock_adjtime` の ADJ_FREQUENCY → ドライバの `aq_ptp_adjfine()`）
3. 平均 約 5 分に 1 回、PHC が +2³² ns 前後飛び、1〜2 秒後に戻る

ベースライン（2026-12-08 10:16〜13:41 の phc2sys ログ。`analysis/baseline_phc2sys.log.gz`）を
`analysis/phc2sys_stats.py` で集計した結果:

| 項目 | 値 |
|------|-----|
| 期間 | 12322 秒（3.42 時間） |
| ジャンプ回数（"clock jumped forward"） | 39 回（平均間隔 316 秒） |
| ジャンプ間隔 ÷ MCP 一周（54.976 秒） | すべて整数（1.00〜29.99。例: 10.99, 9.00, 5.02, 1.00, …） |
| \|offset\| ≥ 1 s の標本 | 78 |
| 定常標本の \|offset\|（s2、開始 300 秒以降、ジャンプ前後 30 秒を除く、9580 標本） | p50 = 78 ns、p95 = 570 ns、p99 = 2058 ns、最大 = 101666 ns |
| 定常標本の freq | +10521〜+145165 ppb |

### 期待する動作

- phc2sys が周波数を調整しているあいだ、PHC は連続して進み、2³² ns 前後の飛びが起きないこと
- その結果、GM の時計が常にシステム時計（NTP 同期）に追従し、§2.1 の PTP 構成が保たれること

### エラーメッセージ

例外・トレースバックは無い。phc2sys のログに次が出る（2026-12-08 の実例）:

```
[11606.697] enp7s0 sys offset       -29 s2 freq  +53449 delay  15739
[11607.697] clockcheck: clock jumped forward or running faster than expected!
[11607.697] enp7s0 sys offset 4294967319 s0 freq  +53449 delay  15556
[11608.711] enp7s0 sys offset 4294967264 s2 freq  +53414 delay  15732
[11609.712] clockcheck: clock jumped backward or running slower than expected!
```

phc2sys は 2 行目以降も PHC をステップさせていない（状態は s0 → s2 で、s1 にはならない）。PHC が戻ったのは phc2sys の操作によるものではない。

## 1.2 原因分析

### 原因箇所

- ソース: Ubuntu カーネル `Ubuntu-hwe-7.0-7.0.0-44.44_24.04.1` タグ
  （git.launchpad.net `~ubuntu-kernel/ubuntu/+source/linux/+git/noble`、コミット `f8a33f0611396cdbc56531d1da30b903c527f928`）。
  実行中のカーネル `7.0.0-44-generic` と同じもの
- ファイル: `drivers/net/ethernet/aquantia/atlantic/hw_atl/hw_atl_b0.c`
  （sha256 `76ff121667e8b5ad56409b0af0487388ea5011abb909976e0f1694b12b4731e7`）
- 関数: `hw_atl_b0_mac_adj_param_calc()`（hw_atl_b0.c:1257-1280）。`hw_atl_b0_adj_clock_freq()`（hw_atl_b0.c:1304-1324）から呼ばれる

  ```c
  	s64 diff_in_mcp_overflow = (fault_in_sec_mac - fault_in_sec_phy) *
  				   4 * AQ_FRAC_PER_NS;

  	diff_in_mcp_overflow = div64_s64(diff_in_mcp_overflow,
  					 AQ_HW_MAC_COUNTER_HZ);
  	adj_fns_val = (ptp_adj_freq->fns_mac + AQ_FRAC_PER_NS *
  		       ptp_adj_freq->ns_mac) + diff_in_mcp_overflow;

  	ptp_adj_freq->mac_ns_adj = div64_s64(adj_fns_val, AQ_FRAC_PER_NS);
  	ptp_adj_freq->mac_fns_adj = adj_fns_val - ptp_adj_freq->mac_ns_adj *
  				    AQ_FRAC_PER_NS;
  ```

- 受け側の構造体（`hw_atl/hw_atl_utils.h:251-258`）。値は FW にそのまま送られる:

  ```c
  struct __packed hw_fw_request_ptp_adj_freq {
  	u32 ns_mac;
  	u32 fns_mac;
  	u32 ns_phy;
  	u32 fns_phy;
  	u32 mac_ns_adj;
  	u32 mac_fns_adj;
  };
  ```

### 原因の説明

1. `hw_atl_b0_adj_clock_freq(ppb)` は、MAC カウンタ（312.5 MHz）と PHY カウンタ（160 MHz）について、
   1 クロックあたりの加算量（`ns_*` + `fns_*`/2³² ns。ppb = 0 なら MAC 3.2 ns、PHY 6.25 ns）を計算して FW に渡す
2. `hw_atl_b0_mac_adj_param_calc()` は、MAC と PHY の加算量の丸め誤差の差を、MCP カウンタ
   （MAC クロック ÷ 4 = 78.125 MHz、32 ビット）が一周する時間（2³² / 78.125 MHz = 54.976 秒）ぶん累積した量
   `diff_in_mcp_overflow` を求め、MAC の加算量に足して `adj_fns_val` とする。
   名前と計算式から、`mac_ns_adj` / `mac_fns_adj` は「MCP カウンタが一周するときの 1 クロックに使う加算量」
   （通常は約 3.2 ns ± 補正）と読める（FW の仕様は非公開のため、この解釈は仮説。ただし下記 4 の実測との一致で裏づけられる）
3. `adj_fns_val` は s64 で、負になりうる。負のとき `div64_s64` は 0 方向に切り捨てるので、
   `adj_fns_val` ≤ −1 ns なら `mac_ns_adj` は −1〜−3 になる。これを u32 に入れると 4294967295〜4294967293 になり、
   FW は「1 クロックで約 2³² ns 進める」と解釈する。これが +2³² ns 前後のジャンプになる
4. 裏づけ（`analysis/adj_model.py` で C の整数演算を再現して確認）:
   - ジャンプの間隔が、すべて MCP 一周（54.976 秒）の整数倍である（上表）
   - ジャンプの量が 2³² ns 前後である
   - ベースラインの定常標本の freq を入れると、20.0% の標本で `mac_ns_adj` < 0 になる。
     ここから見込まれる平均ジャンプ間隔は 54.976 / 0.200 = 275 秒で、実測の 316 秒とおおむね一致する
     （FW が値を使うのは MCP 一周の瞬間だけで、その瞬間の freq は全標本の分布と完全には一致しないため、差は想定内）
5. 同じ不具合は netdev に報告済み（2024-07「net: atlantic: PHC time jumps ~4 seconds there and back on AQC107」）。
   負の値を 0 に切り詰めると止まることを報告者が確認し、Marvell も当面の策として認めた。上流（v7.0 時点）は未修正。
   2019 年の PTP 対応当初からのコードで、カーネル 6.17 でも同じ現象が起きていた

**PHC が 1〜2 秒後に戻る仕組みは原因未特定。** 仮説: FW が MAC 側の時計を PHY 側の時計から定期的に合わせ直している。
修正はジャンプの引き金（負の値）を取り除くものなので、戻る仕組みが分からなくても修正の成否には影響しない。

**カメラ（PTP Slave）への影響は未確認。** GM が送る Sync のタイムスタンプが同じ時計から取られるなら、
ジャンプ中はカメラにも 4.29 秒ずれた時刻が届く（仮説）。本案件の確認方法（1.5）は GM 側の PHC で判定する。

### 根本原因 or 表面的原因

- **根本原因**: 負になりうる s64 の値を、符号の扱いを決めずに u32 のフィールドに入れていること
- **今回の修正（切り詰め）の位置づけ**: 負の値を FW に正しく渡す方法（FW が負の補正をどう表すか）は公開されていない。
  そのため「負の補正を表す」のではなく「負の補正を捨てる」応急処置であり、厳密な修正ではない（ユーザー了承済み）
- **捨てる補正の大きさ**: ベースラインの定常 freq 範囲（+10521〜+145165 ppb）を全数走査した結果、切り詰め対象の
  `adj_fns_val` は −3.664〜−0.015 ns。切り詰めによる変化は MCP 一周（54.976 秒）あたり最大 3.664 ns、
  周波数に換算して 0.067 ppb 以下である。phc2sys は毎秒の周波数調整でこれを吸収できる
  （ベースラインの定常 \|offset\| の p50 は 78 ns で、変化量はその 1/20 程度）

## 1.3 修正内容

### 方式

ユーザー決定済み: `hw_atl_b0_mac_adj_param_calc()` で負の `adj_fns_val` を 0 に切り詰めるパッチを、実行中のカーネルと同じ
Ubuntu タグの atlantic ソースに当て、DKMS でビルドして in-tree の atlantic を置き換える。

あわせて、**カーネルを 7.0.0-44-generic に固定する**（ユーザー決定、2026-12-08）。理由:

- カーネルモジュールは、ビルドしたカーネルと同じカーネルでしか読み込めない（vermagic と、カーネル内部関数の識別値で照合される）。
  修正版ドライバを使い続けるには、カーネルを変えないしかない
- 新しいカーネルが入るたびに DKMS でビルドし直す方式は、自動では失敗しうる（古いソースが新しいカーネルでビルドできない、
  新しいカーネルのソースを取得できない、パッチが当たらない）。失敗すると修正前のドライバに戻るが、誰も気づかない
- 開発機では、2026-08-07 に unattended-upgrades が入れた新カーネルで NVIDIA の DKMS ビルドが失敗し、起動できなくなった実績がある
- 代償: カーネルのセキュリティ更新が止まる（ユーザー了承済み）。カーネルを更新するときは、人が決めて (4) の手順で行う

固定が外れた・修正版が読み込まれていない場合に気づけるよう、ログイン時の自己チェック（(5)(6)）を置く。

不採用（README.md 参照）: NIC の交換、phc2sys を止めて `phc_ctl set` を一度だけ使う、内蔵 Realtek（PHC が無い）。

### 変更対象ファイル（リポジトリ）

新しいディレクトリ `tools/dkms/atlantic-ptpfix/` を作り、次の 6 ファイルを置く。ドライバのソース本体はリポジトリに置かない
（取得スクリプトでタグから取得し、コミットとハッシュで同一性を確かめる）。

#### (1) `tools/dkms/atlantic-ptpfix/0001-net-atlantic-clamp-negative-mac-adj.patch`（新規）

atlantic ディレクトリを基準にしたパス（`patch -p1` を atlantic ディレクトリで適用）。内容は次のとおり（実際に生成して、
タグのソースに当たることを確認済み）:

```diff
--- a/hw_atl/hw_atl_b0.c
+++ b/hw_atl/hw_atl_b0.c
@@ -1274,6 +1274,13 @@ hw_atl_b0_mac_adj_param_calc(struct hw_fw_request_ptp_adj_freq *ptp_adj_freq,
 	adj_fns_val = (ptp_adj_freq->fns_mac + AQ_FRAC_PER_NS *
 		       ptp_adj_freq->ns_mac) + diff_in_mcp_overflow;
 
+	/* mac_ns_adj and mac_fns_adj are u32, so a negative value would be
+	 * sent to FW as about 2^32 ns and the PHC would jump by ~4.29 s.
+	 * Clamp it to 0 (SynchroCap bug-010).
+	 */
+	if (adj_fns_val < 0)
+		adj_fns_val = 0;
+
 	ptp_adj_freq->mac_ns_adj = div64_s64(adj_fns_val, AQ_FRAC_PER_NS);
 	ptp_adj_freq->mac_fns_adj = adj_fns_val - ptp_adj_freq->mac_ns_adj *
 				    AQ_FRAC_PER_NS;
```

- 修正前: `adj_fns_val` が負のまま分割され、`mac_ns_adj` が −1〜−3 なら u32 で約 2³² になる
- 修正後: `adj_fns_val` < 0 なら 0 にしてから分割する。`mac_ns_adj` と `mac_fns_adj` は常に 0 以上になる
  （`analysis/adj_model.py --scan` で、定常 freq 範囲の全 ppb について `mac_ns_adj` ≥ 0 を確認済み）
- 切り詰めを `mac_ns_adj` の分割後ではなく分割前に行う理由: −1 ns < `adj_fns_val` < 0 のとき、分割後は `mac_ns_adj` = 0 で
  `mac_fns_adj` だけが負になる。分割前に切り詰めれば両方を一度に 0 以上にできる

#### (2) `tools/dkms/atlantic-ptpfix/dkms.conf`（新規）

```
PACKAGE_NAME="atlantic-ptpfix"
PACKAGE_VERSION="7.0.0-44.44"
BUILT_MODULE_NAME[0]="atlantic"
DEST_MODULE_LOCATION[0]="/updates/dkms"
MAKE[0]="make -C ${kernel_source_dir} M=${dkms_tree}/${PACKAGE_NAME}/${PACKAGE_VERSION}/build modules"
CLEAN="make -C ${kernel_source_dir} M=${dkms_tree}/${PACKAGE_NAME}/${PACKAGE_VERSION}/build clean"
AUTOINSTALL="yes"
BUILD_EXCLUSIVE_KERNEL="^7\.0\.0-44-generic$"
```

- `BUILD_EXCLUSIVE_KERNEL` で、ソースの取得元と同じカーネル（7.0.0-44-generic）にだけビルドする。
  別のカーネルに古いソースを当てると、Ubuntu 側のドライバ変更と食い違うおそれがあるため。
  カーネルは固定する（上記「方式」）ので、通常はこの制限に当たらない。固定を外して更新した場合は in-tree のドライバ（未修正）に戻り、
  (5) の自己チェックが警告する。そのときの手順は (4) の README に書く
- Ubuntu の `/etc/depmod.d/ubuntu.conf` は `search updates ubuntu built-in` で、`updates/` のモジュールが in-tree より優先される（確認済み）

#### (3) `tools/dkms/atlantic-ptpfix/fetch_source.sh`（新規）

root 権限なしで、DKMS に渡すソースを作業ディレクトリに作るスクリプト。仕様:

- 使い方: `tools/dkms/atlantic-ptpfix/fetch_source.sh <出力ディレクトリ>`（出力ディレクトリは存在してはならない。存在したらエラー終了）
- 先頭に定数として持つ: リポジトリ URL `https://git.launchpad.net/~ubuntu-kernel/ubuntu/+source/linux/+git/noble`、
  タグ `Ubuntu-hwe-7.0-7.0.0-44.44_24.04.1`、期待コミット `f8a33f0611396cdbc56531d1da30b903c527f928`、
  パッチ適用前の `hw_atl/hw_atl_b0.c` の期待 sha256 `76ff121667e8b5ad56409b0af0487388ea5011abb909976e0f1694b12b4731e7`
- 手順:
  1. `set -euo pipefail`。`mktemp -d` で一時ディレクトリを作り、`trap` で終了時に消す
  2. `git clone --depth 1 --no-checkout --branch <タグ> <URL> <一時>/src`
  3. `git -C <一時>/src sparse-checkout set drivers/net/ethernet/aquantia/atlantic` → `git -C <一時>/src checkout`
  4. `git -C <一時>/src rev-parse HEAD` が期待コミットと一致しなければエラー終了
  5. `hw_atl/hw_atl_b0.c` の sha256 が期待値と一致しなければエラー終了
  6. atlantic ディレクトリを出力ディレクトリにコピーする
  7. `patch -d <出力> -p1 --forward < <スクリプトのディレクトリ>/0001-net-atlantic-clamp-negative-mac-adj.patch`（失敗したらエラー終了）
  8. `dkms.conf` を出力ディレクトリにコピーする
  9. 次に実行する sudo コマンド（(4) の README の「インストール」）を表示する
- `--filter=blob:none` は使わない（launchpad のサーバーが対応していない。2026-12-08 に確認）

#### (4) `tools/dkms/atlantic-ptpfix/README.md`（新規）

利用者向けの手順書。次の節を持つ。sudo のコマンドは通常のターミナルでユーザーが実行する（Claude Code からは実行しない）。

- **目的**: bug-010 へのリンクと、何を直すか（1 段落）
- **対象**: StarTech TB310G2（AQC107、FW 3.1.121）、カーネル 7.0.0-44-generic
- **ソースの準備**（root 不要）: `tools/dkms/atlantic-ptpfix/fetch_source.sh /tmp/atlantic-ptpfix-7.0.0-44.44`
- **インストール**:

  ```bash
  sudo cp -r /tmp/atlantic-ptpfix-7.0.0-44.44 /usr/src/atlantic-ptpfix-7.0.0-44.44
  sudo dkms add -m atlantic-ptpfix -v 7.0.0-44.44
  sudo dkms build -m atlantic-ptpfix -v 7.0.0-44.44
  sudo dkms install -m atlantic-ptpfix -v 7.0.0-44.44
  sudo update-initramfs -u -k 7.0.0-44-generic
  sudo apt-mark hold linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04 \
      linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic \
      linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44 \
      linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic
  mkdir -p ~/.config/autostart
  sed "s#@REPO@#$(git rev-parse --show-toplevel)#" tools/dkms/atlantic-ptpfix/atlantic-ptpfix-check.desktop \
      > ~/.config/autostart/atlantic-ptpfix-check.desktop
  sudo reboot
  ```

  `apt-mark hold` の対象の選び方（2026-12-08 時点の `dpkg -l` で確認した、7.0.0-44 に属するパッケージとメタパッケージ）:
  - メタパッケージ 3 つ（`linux-generic-hwe-24.04` ほか）: 新しい版のカーネル（7.0.0-45 など）が入るのを止める
  - 版付きのパッケージ（`linux-image-7.0.0-44-generic` ほか）: 同じ版名のまま中身だけ更新されると、in-tree のモジュールとヘッダーが
    差し替わり、DKMS でビルドした修正版と食い違うおそれがあるため、これも止める
  - unattended-upgrades（`/etc/apt/apt.conf.d/20auto-upgrades` で有効）は hold されたパッケージを更新しない

  最後の 2 行（autostart）は sudo なしで実行する。`~/.config/autostart` は録画に使うデスクトップのユーザーのもの。

  `update-initramfs` が要る理由: atlantic は initramfs に入っている（`lsinitramfs` で確認済み）。更新しないと起動時に in-tree 版が読み込まれる。
  再起動で入れ替える理由: 動作中に `rmmod` すると enp7s0 が落ち、ptp4l / phc2sys も止める必要があるため、再起動のほうが確実
- **確認**（再起動後）:
  - `dkms status` に `atlantic-ptpfix/7.0.0-44.44, 7.0.0-44-generic, x86_64: installed` が出る
  - `modinfo -n atlantic` が `/lib/modules/7.0.0-44-generic/updates/dkms/` 配下を指す
  - `cat /sys/module/atlantic/srcversion` と `modinfo -F srcversion atlantic` が一致する
  - `lsinitramfs /boot/initrd.img-7.0.0-44-generic | grep atlantic` が `updates/dkms` 配下の atlantic を含む
  - `apt-mark showhold` に上記 11 パッケージがすべて出る
  - `tools/dkms/atlantic-ptpfix/check_atlantic.sh` が終了コード 0 で `OK` を出す
- **元に戻す**:

  ```bash
  sudo dkms remove -m atlantic-ptpfix -v 7.0.0-44.44 --all
  sudo rm -rf /usr/src/atlantic-ptpfix-7.0.0-44.44
  sudo update-initramfs -u -k 7.0.0-44-generic
  sudo apt-mark unhold linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04 \
      linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic \
      linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44 \
      linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic
  rm -f ~/.config/autostart/atlantic-ptpfix-check.desktop
  sudo reboot
  ```

- **カーネルを更新したいとき**: カーネルは固定してあり、自動では更新されない。更新する場合は人が決めて行う。
  新しいカーネルでは DKMS がビルドしない（`BUILD_EXCLUSIVE_KERNEL`）ため、そのままでは in-tree の atlantic（未修正）に戻る。
  先に新しいカーネルに対応するタグでパッチ・定数・`dkms.conf` を作り直す案件を起票し、それが済んでから hold を外して更新する
- **自己チェックの警告が出たとき**: 警告の内容（カーネルが変わった／修正版が読み込まれていない／hold が外れている）に従い、
  「確認」の項目を順に調べる。録画の前に解消する
- **見分け方**: `journalctl -u phc2sys-gm | grep "clock jumped"` に出て、オフセットが 2³² ns（4294967296）前後なら本不具合

#### (5) `tools/dkms/atlantic-ptpfix/check_atlantic.sh`（新規）

修正版ドライバが効いている状態かを確かめるスクリプト。root 不要。仕様:

- 使い方: `tools/dkms/atlantic-ptpfix/check_atlantic.sh`（引数なし）
- 定数: 期待カーネル `7.0.0-44-generic`、hold を期待するパッケージ（(4) の `apt-mark hold` と同じ 11 個）
- 次を順に調べ、満たさない項目をすべて集める:
  1. `uname -r` が期待カーネルと一致する
  2. `/lib/modules/$(uname -r)/updates/dkms/` に `atlantic.ko` または `atlantic.ko.zst` がある
  3. `/sys/module/atlantic/srcversion` が読め、2 のファイルの `modinfo -F srcversion` と一致する
  4. `apt-mark showhold` の出力に、期待する 11 パッケージがすべて含まれる
- すべて満たす: `OK` を標準出力に出し、終了コード 0
- 1 つでも満たさない: 満たさない項目を 1 行ずつ標準エラーに出し、`logger -t atlantic-ptpfix -p user.err` で同じ内容をジャーナルに記録する。
  環境変数 `DISPLAY` または `WAYLAND_DISPLAY` があり `notify-send` が使えれば、
  `notify-send -u critical "atlantic-ptpfix: PTP の修正版ドライバが無効" "<満たさない項目>"` で通知する。終了コード 1
- `set -u` を使い、各項目の失敗で途中終了しない（全項目を調べてから判定する）

#### (6) `tools/dkms/atlantic-ptpfix/atlantic-ptpfix-check.desktop`（新規）

ログイン時に (5) を実行する autostart のテンプレート。`@REPO@` はインストール時に `sed` でリポジトリの絶対パスに置き換える（(4) の「インストール」）。

```
[Desktop Entry]
Type=Application
Name=atlantic-ptpfix check
Comment=SynchroCap bug-010: PTP の修正版 atlantic ドライバが有効かを確認する
Exec=@REPO@/tools/dkms/atlantic-ptpfix/check_atlantic.sh
Terminal=false
X-GNOME-Autostart-enabled=true
```

- ログイン時を選んだ理由: 録画はデスクトップの GUI アプリで行うので、録画する人は必ずログインし、通知を目にする
  （開発機は X11 セッション、`notify-send` あり。2026-12-08 に確認）

### 変更しないファイル

| ファイル | 理由 |
|---------|------|
| `src/` 配下のアプリのコード | 不具合はドライバ層にあり、アプリの動作は変えない |
| `/etc/ptp4l-gm.conf`、`ptp4l-gm.service`、`phc2sys-gm.service` | 設定は正しく、ドライバを直せば同じ設定のまま動く。phc2sys の周波数調整は止めない（`phc_ctl set` 一度きり案はユーザー却下） |
| `docs/requirements.md`、`docs/feature_design.md` | 要求（§2.1）自体は変わらない。ドライバの回避策はアプリの設計の範囲外 |

### 修正が設計書に沿っているか

アプリの設計書（`docs/feature_design.md`）の範囲外のため、設計書の変更は不要。
環境構築の手順（`README.md` の PTP の節、`docs/TECH_STACK.md`）には、完了処理（ステップ8）で次を追記する:

- `README.md` の PTP の節（`ethtool -T` の確認の後）に次の注記を 1 つ加える:
  > GM の NIC に Aquantia AQC107（ドライバ atlantic。例: StarTech TB310G2）を使う場合、ドライバの不具合で PHC が約 4.29 秒飛ぶことがある（bug-010）。修正版のドライバの手順 `tools/dkms/atlantic-ptpfix/README.md` は**開発機 aurora2 専用**である（ルートディスク・PCI アドレス・復旧用カーネルを aurora2 の値で固定している）。他の PC では手順を実行せず、別案件として扱う
  （イテレーション2 で「開発機専用」の限定を加えた。codex-16 指摘1）
- `docs/TECH_STACK.md` の ptp4l の行の下に 1 行追加:
  `| atlantic-ptpfix（DKMS） | AQC107 の PHC ジャンプ回避（bug-010） | 開発機 aurora2 の環境構築時のみ | tools/dkms/atlantic-ptpfix/ |`
- `CLAUDE.md` のディレクトリ構成に `tools/dkms/atlantic-ptpfix/` を追加する（現在のツリーには `tools/` 自体が無いため、`tools/` とその下の本ディレクトリの 2 行を `dev/` の前に加える）

### スコープ外（調査中に発見した別問題）

同じ関数で、`(fault_in_sec_mac - fault_in_sec_phy) * 4 * AQ_FRAC_PER_NS` が s64 で桁あふれする
（定常 freq 範囲の 37.1% の ppb で発生。`analysis/adj_model.py --scan` で確認）。桁あふれした値は補正量として意味を持たず、
補正が最大で十数 ns ずれる。BUGFIX_STANDARD 2.3 に従い本案件では直さない。理由:

- 桁あふれの修正は FW に渡す値を大きく変え、FW 側の解釈が非公開のため影響を事前に評価できない。切り詰めは報告者と Marvell が確認済みの範囲にとどまる
- ベースラインでは、桁あふれを含んだまま定常 \|offset\| p50 = 78 ns で同期できている
- 桁あふれを直しても負の値は残る（±100000 ppb の全数で、桁あふれなしでも 9.5% が負）。切り詰めは桁あふれ修正の有無によらず必要

必要になれば別案件として起票する。

## 1.4 影響範囲

### 他の機能への影響

| 対象 | 影響 | 評価 |
|------|------|------|
| PHC の周波数調整（`adjfine`） | MCP 一周ごとの 1 クロックの加算量が、負になる場合だけ 0 になる（変化は最大 3.664 ns / 54.976 秒） | 本修正の目的。phc2sys が吸収する |
| PHC の時刻設定・オフセット調整（`settime` / `adjtime`） | 変更なし（別の関数 `hw_atl_b0_adj_sys_clock()` を通る） | 影響なし |
| NIC の通信（送受信、MACsec、フィルタ） | 変更なし（パッチは PTP の周波数調整の 1 関数のみ） | 影響なし。ただしモジュールを丸ごと入れ替えるため、確認項目に通信の確認を含める |
| AQC113 等（hw_atl2） | パッチは hw_atl_b0（AQC107 系）のみ | 影響なし |
| アプリ（SynchroCap） | コード変更なし。GM の PHC が飛ばなくなる | 改善 |

### リグレッションリスク

- **ビルドの失敗・不一致**: タグ・コミット・ハッシュを固定し、`BUILD_EXCLUSIVE_KERNEL` で同じカーネルだけにビルドする。
  パッチ適用済みソースが一時ディレクトリで `make -C /lib/modules/7.0.0-44-generic/build M=... modules` によりビルドできることを確認済み（vermagic `7.0.0-44-generic`）
- **起動時に in-tree 版が読み込まれる**: initramfs を更新しないと起きる。手順に `update-initramfs` と確認項目（`srcversion` の一致）を入れる
- **カーネル更新で修正が外れる**: カーネルを hold で固定するので、自動更新では起きない。人が hold を外した場合や DKMS の登録を消した場合は起きうるが、
  (5)(6) の自己チェックがログイン時に通知する。外れても通信は in-tree 版で従来どおり動くので、ネットワークが使えなくなることは無い
- **カーネルのセキュリティ更新が止まる**: 固定の代償として受け入れる（ユーザー決定）。更新は (4) の手順で人が行う
- **署名**: Secure Boot は無効（`mokutil --sb-state` で確認済み）。署名の無いモジュールでも読み込める（既に NVIDIA の DKMS モジュールで同じ状態）
- **切り詰めによる同期精度の悪化**: 変化は 0.067 ppb 以下で、1.5 の判定基準 C2 で確認する

## 1.5 確認方法

### テスト項目

1. パッチ適用済みのソースが、取得スクリプトで再現でき、7.0.0-44-generic 向けにビルドできること
2. 修正版のモジュールが起動時に読み込まれ、カーネルが固定され、自己チェックが動くこと
3. PHC のジャンプが起きないこと（判定基準 C1）
4. 同期精度が悪くならないこと（判定基準 C2）
5. GM としての動作とカメラの PTP 同期が保たれること（判定基準 C3）

### 自動テスト

カーネルモジュールは pytest で実行できないため、`tests/` へのテスト追加は行わない。代わりに次を実装時に行う（root 不要）:

- `fetch_source.sh` を一時ディレクトリに実行し、コミットとハッシュの検証、パッチの適用が成功すること
- その出力を `make -C /lib/modules/7.0.0-44-generic/build M=<出力> modules` でビルドし、`atlantic.ko` ができること、
  `modinfo` の vermagic が `7.0.0-44-generic` であること
- インストール前の開発機で `check_atlantic.sh` を実行し、終了コード 1 で、(5) の項目 2・3・4 が満たさない項目として出ること
  （項目 1 はカーネルが 7.0.0-44-generic なので出ない）。あわせて `journalctl -t atlantic-ptpfix` に同じ内容が記録されること。
  警告の経路の確認であり、インストール後に OK になることは手動テストで確認する
- 既存テストのリグレッション確認: `micromamba run -n SynchroCap pytest -v`（アプリは変わらないが、フローどおり全件実行する）。
  結果は `tests/results/bug-010_test_result.txt` に保存する

### 手動テスト（実機確認）

本確認は CLAUDE.md「実験・検証の進め方」に従う。判定基準は以下で定義し、本 investigation.md の Codex レビューで確定させる（criteria lock）。
各フェーズの直前予測と照合は `docs/issues/bug-010-atlantic-phc-time-jump/experiments/fix-verification/experiment_log.md` に記録する。

**答える問い**: 修正版ドライバで、PHC の 2³² ns ジャンプは無くなり、同期精度は保たれるか。

**手順**:

1. `tools/dkms/atlantic-ptpfix/README.md` の「ソースの準備」「インストール」をユーザーが実行し、再起動する
2. 「確認」の 6 項目を確認する（テスト項目 2）。ログインしたときに自己チェックの通知が出ないことも確認する
3. 再起動から 6 時間以上、PC を通常どおり動かす（ptp4l-gm / phc2sys-gm は自動起動。スリープさせない）
4. `journalctl -b -u phc2sys-gm --no-pager -o short-iso > docs/issues/bug-010-atlantic-phc-time-jump/experiments/fix-verification/after_phc2sys.log` で保存し、
   `python3 -I docs/issues/bug-010-atlantic-phc-time-jump/analysis/phc2sys_stats.py <保存したログ>` で集計する（既定値 `--warmup 300 --exclude 30`。ベースラインと同じ条件）
5. `journalctl -b -u ptp4l-gm --no-pager -o cat | grep "port 1 (enp7s0)"` で、enp7s0 のポート状態の遷移を確認する
6. カメラを接続した状態で、アプリの Tab4（Camera Settings Viewer）の PTP 整合性チェック（feat-024 の「PTP」「PTP Status」列）を実行する

**判定基準**:

| ID | 基準 | 合格ライン | 根拠 |
|----|------|-----------|------|
| C1 | ジャンプが無い | 6 時間以上の連続ログで、"clock jumped forward" = 0 回、かつ \|offset\| ≥ 1 s の標本 = 0 | ベースラインの平均間隔 316 秒から、6 時間で見込まれるジャンプは約 68 回。修正が効いていなければ 0 回になる確率は e^−68 で無視できる |
| C2 | 同期精度が悪化しない | 定常 \|offset\| の p50 ≤ 156 ns、かつ p99 ≤ 4116 ns（ベースラインの 2 倍） | 切り詰めによる変化は 0.067 ppb 以下で、オフセットへの影響は測定できない大きさと見込む。日による差（温度・負荷）を 2 倍の幅で許容する |
| C3 | GM 動作とカメラ同期 | (a) ptp4l のログに `port 1 (enp7s0): assuming the grand master role` が 1 回以上あり、その後に enp7s0 が MASTER 以外の状態（LISTENING / UNCALIBRATED / SLAVE / FAULTY）へ遷移していない。(b) Tab4 で、接続した全カメラの「PTP」列が有効、「PTP Status」列が `Slave` である | §2.1 の構成（PC が GM、カメラが Slave）が保たれていることの確認。Tab4 は GM がどのノードかを表示しないため、GM 側は ptp4l のログで確認する |

- C1・C2・C3 のすべてを満たしたら合格。1 つでも満たさなければ不合格とし、investigation.md にイテレーション2 として追記する
- C1 で "clock jumped" が出た場合は、そのときのオフセットが 2³² ns 前後か（本不具合の再発）、それ以外か（別の原因）を記録する
- 予測の枠（各フェーズの直前に値を記録する項目）: ジャンプ回数、定常 \|offset\| の p50 / p99、定常 freq の範囲

---

## イテレーション2 (2026-12-08)

イテレーション1の手順でインストールして再起動したところ、修正版ドライバが読み込まれなかった（実機確認のフェーズ1で発見）。
本イテレーションはその原因と、インストール手順の修正を扱う。パッチ・dkms.conf・カーネル固定・自己チェック・判定基準 C1・C2 は変えない（C3 は §1.5「手動テスト」で置き換える。codex-16 指摘5）。

## 1.1 不具合の特定（イテレーション2）

### 対応する要求ID・設計セクション

イテレーション1と同じ（`docs/requirements.md` §2.1）。対象はイテレーション1の §1.3 (4)「インストール」と §1.4「リグレッションリスク」の誤り。

### 現在の動作

2026-12-08 14:38〜14:39 に `tools/dkms/atlantic-ptpfix/README.md` の「インストール」を実行し、再起動した。結果:

| 確認項目（README「確認」） | 結果 |
|------------|------|
| `dkms status` | `atlantic-ptpfix/7.0.0-44.44, 7.0.0-44-generic, x86_64: installed`（満たす） |
| `modinfo -n atlantic` | `/lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko.zst`（満たす） |
| `/sys/module/atlantic/srcversion` と `modinfo -F srcversion atlantic` | `DF62284C34E41DB305F07E5`（読み込み中）と `1F0782E00FFA52111CF4E39`（DKMS 版）で**一致しない** |
| `lsinitramfs … \| grep atlantic` | `kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst`（in-tree 版）のみで、**`updates/dkms` を含まない** |
| `apt-mark showhold` | 11 パッケージすべて（満たす） |
| `check_atlantic.sh` | 終了コード 1。ログイン時（14:42:27）に「読み込み中の atlantic の srcversion（DF62…）が DKMS 版（1F07…）と一致しない」を通知・記録（自己チェックは設計どおり動作） |

`update-initramfs -u -k 7.0.0-44-generic` は 14:39:13 に実行され、`/boot/initrd.img-7.0.0-44-generic` は 14:39:16 に更新されている（手順の漏れではない）。

### 期待する動作

再起動後、読み込まれている atlantic が DKMS 版（修正版）であること（srcversion が一致すること）。

### エラーメッセージ

なし（自己チェックの通知と `journalctl -t atlantic-ptpfix` の記録のみ）。

## 1.2 原因分析（イテレーション2）

### 原因箇所

- `/usr/share/initramfs-tools/hook-functions:757-764`（`auto_add_modules` の `net` の分岐）:

  ```sh
  		net)
  			exclude="cdc_mbim|ipheth|qmi_wwan|sierra_net|veth|xen-netback"
  			exclude_dir="isdn|net/ethernet|net/phy|net/team|uwb|wan|wireless"
  			_call_dracut_install -P "/((${exclude})\.ko|(${exclude_dir})/)" \
  				-s "eth_type_trans|register_virtio_device|usbnet_open" \
  				"=drivers/net"
  			modules="$modules =drivers/net/ethernet =drivers/net/mdio"
  ```

- 開発機の `/etc/initramfs-tools/initramfs.conf` は `MODULES=most`（既定）で、`mkinitramfs` は `auto_add_modules` を呼ぶ（`/usr/sbin/mkinitramfs:357-377`）

### 原因の説明

- `=drivers/net/ethernet` は「`/lib/modules/<版>/kernel/drivers/net/ethernet` 配下をディレクトリの場所で丸ごと入れる」指定である。
  DKMS 版がある `updates/dkms/` はこの場所の外なので入らず、initramfs には in-tree 版の atlantic だけが入る
- 起動時、initramfs の段階で in-tree 版が読み込まれる。いったん読み込まれたモジュールは、ルートファイルシステムに切り替わった後も入れ替わらない
- イテレーション1は「`update-initramfs` を実行すれば `updates/` の修正版が initramfs に入る」と想定していた。atlantic が initramfs に入っていることは確かめたが、
  どのファイルが入るかは確かめていなかった（確認漏れ）

### 根本原因 or 表面的原因

根本原因（initramfs-tools のモジュールの選び方を想定し誤った）。ドライバのパッチ自体の問題ではない。

## 1.3 修正内容（イテレーション2）

### 方式

**initramfs から atlantic を外す**。initramfs-tools のフック（`/etc/initramfs-tools/hooks/`）で、7.0.0-44-generic の initramfs を作るときに、DKMS 版があれば atlantic を取り除く。
フックの配置と initramfs の作り直しは、やり直して安全なコマンドを `&&` でつないで行い（DKMS の段階は含めない。(8) の「やり直しの範囲」）、最後に読み取り専用の確認スクリプト（(8)）で確かめ、すべて OK のときだけ人が再起動する。
atlantic は起動の後半にルートファイルシステムから読み込まれ、そのときは `/lib/modules/7.0.0-44-generic/modules.dep` に従って DKMS 版が選ばれる。

不採用: フックで initramfs 内の in-tree 版を DKMS 版で上書きする案。動作はするが、initramfs 内のファイルの中身が場所と食い違い、
仕組みが分かりにくい。DKMS 版が無い状況（カーネル変更時など）の扱いも増える。

### 前提の確認（2026-12-08 に実施済み）

**(a) フックが動く順番**（`/usr/sbin/mkinitramfs`）:

1. `auto_add_modules`（363 行）で in-tree 版の atlantic がコピーされる
2. `/usr/share/initramfs-tools/hooks` のフック（445 行）→ `apply_add_modules`（447 行）
3. `${CONFDIR}/hooks`（= `/etc/initramfs-tools/hooks`）のフック（448 行）← **本フックはここで動く**
4. `hidden_dep_add_modules`（456 行）
5. `depmod -a -b "${DESTDIR}"`（459 行）で initramfs 内の modules.dep を作り直す

4 の `hidden_dep_add_modules`（`hook-functions:848-`）は、initramfs 内にあるモジュールに付随するモジュール（crc32c、mlx4_ib など固定の対応表）を足すだけで、
atlantic を足すことは無い（atlantic は対応表に無い。`modinfo -F softdep atlantic` は空）。
5 の depmod が本フックの後に動くので、atlantic を消しても modules.dep に参照が残らない。

**(b) フック名の規則**（`hook-functions:911-945` の `set_initlist`）: ファイル名は英数字・`.`・`_`・`-` のみ、実行権限があり、`sh -n` が通ること。
本フックは `/etc/initramfs-tools/hooks/atlantic-ptpfix`（実行権限 0755）として置く。

**(c) 試作での確認**（システムは変更せず、スクラッチパッドで実施）: `/etc/initramfs-tools` を一時ディレクトリに複製して (7) のフックを置き、
`mkinitramfs -d <複製> -o <一時>/<版>.img <版>` を root なしで 7.0.0-44-generic と 6.17.0-35-generic について実行した（mkinitramfs の終了コードはどちらも 0）。
`lsinitramfs` の終了コードもすべて 0 で、一覧を最後まで取得できたことを確かめたうえで比べた。

| 項目 | 現在の `/boot` の initramfs | フックありの試作 |
|------|-----------------|----------------|
| 7.0.0-44-generic の `.ko` を含む行の数（`lsinitramfs \| grep -c '\.ko'`） | 938 | 937 |
| 7.0.0-44-generic の `.ko` の行の差分（`diff`） | — | 消えたのは `usr/lib/modules/7.0.0-44-generic/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst` の 1 行だけ。増えた行は無い |
| 7.0.0-44-generic の initramfs 内の modules.dep の atlantic の行（`unmkinitramfs` で展開して確認） | — | 0 行（全 937 行） |
| 6.17.0-35-generic の `.ko` を含む行の数 / atlantic | 915 / あり | 915 / あり（フックは版が違うので何もしない） |

modules.dep の確認は、版を限定しない最初の案のフックで行った（7.0.0-44-generic に対する動作は同じ）。版の限定は codex-04 の指摘2を受けて加えた。

**(d) ルートファイルシステムからの読み込み先**: `modprobe --show-depends atlantic` は
`insmod …/kernel/drivers/net/macsec.ko.zst` → `insmod …/updates/dkms/atlantic.ko.zst` を返す（DKMS 版が選ばれる）。

**(e) initramfs の段階でネットワークを使わないこと**:

| 確認したこと | 結果 |
|------------|------|
| ルートファイルシステム | `/dev/nvme0n1p2`（内蔵 NVMe、ext4） |
| カーネルの起動オプション（`/proc/cmdline`） | `root=UUID=857e5b03-… ro quiet splash vt.handoff=7`。`ip=`、`nfsroot=` は無い |
| `/etc/fstab` | `/`、`/boot/efi`、swap のみ。ネットワークのマウントは無い |
| `/etc/crypttab` | 無い。clevis、tang も入っていない |
| dropbear、open-iscsi | 入っていない（`nfs-common` は入っているが、fstab・起動オプションに NFS は無い） |
| `/etc/initramfs-tools/` の conf.d・hooks・scripts | すべて空 |

**(f) NIC が使えるようになる時刻**（直近 4 回の起動の `journalctl -k`）:

| 起動 | initramfs での probe | Thunderbolt の再接続（`pciehp: Slot(6): Card present`） | probe 成功（`enp7s0: renamed from eth0`） |
|------|------------------|------------------------|------------------------|
| 今回（0） | 1.79 秒、失敗（`Bad FW version detected: ffffffff`、`-95`） | 6.46 秒 | 7.02 秒 |
| -1 | 1.80 秒、失敗（-95） | 6.40 秒 | 6.96 秒 |
| -2 | 1.80 秒、失敗（-95） | 7.46 秒 | 8.02 秒 |
| -3 | 0.90 秒、失敗（-95） | 3.69 秒 | 4.25 秒 |

- initramfs での probe は毎回失敗しており、NIC が使えるようになるのは、毎回ルートファイルシステムに切り替わった後（今回はルートのマウントが 4.32 秒）の Thunderbolt の再接続のときである。
  再接続は `bolt.service`（Thunderbolt の認可）の開始後に起きており、atlantic の有無とは関係しない
- フックで initramfs から外すと、失敗していた 1 回目の probe が無くなる。成功している再接続時の probe は、udev がルートファイルシステムから atlantic を読み込んで行う。
  このとき (d) により DKMS 版が使われる。NIC が使えるようになる時刻は今と同じ（起動後 4〜8 秒）見込み
- **未確認**: 実際にフックありで起動したときの動作（初回 probe が無くなっても、再接続時の probe が同じ経過になるか）。手動テストのフェーズ1で、P1-1〜P1-9 の判定基準で確認する。
  万一起動や NIC に問題が出た場合は、GRUB のメニュー（5 秒表示）から 6.17.0-35-generic で起動して復旧できる。
  フックは 7.0.0-44-generic 以外では何もせず、適用スクリプトは 6.17.0-35-generic の initramfs が変わっていないことを確かめる（(8)）
- 補足: 表の「initramfs での probe」の時刻は probe の開始側（`enabling device`）の時刻である。失敗（`-95`）の記録は順に 1.861 / 1.872 / 1.868 / 0.974 秒

### 変更対象ファイル（リポジトリ）

#### (7) `tools/dkms/atlantic-ptpfix/initramfs-hook`（新規、実行権限を付ける）

(c) の試作で使ったものと同じ処理。内容:

```sh
#!/bin/sh
# SynchroCap bug-010: initramfs から atlantic を除く。
# initramfs-tools は drivers/net/ethernet をディレクトリ単位でコピーするため、DKMS の修正版
# （updates/dkms）ではなく in-tree 版が入り、起動時に先に読み込まれてしまう。initramfs に
# atlantic が無ければ、起動後にルートファイルシステムの modules.dep に従って修正版が読み込まれる。
# 対象は 7.0.0-44-generic で、かつ DKMS 版がある場合だけ。それ以外の版では何もしない。
# 配置先: /etc/initramfs-tools/hooks/atlantic-ptpfix（実行権限 0755）
PREREQ=""
prereqs() { echo "$PREREQ"; }
case "$1" in
prereqs) prereqs; exit 0 ;;
esac
[ "${version}" = "7.0.0-44-generic" ] || exit 0
ls "/lib/modules/${version}/updates/dkms/"atlantic.ko* >/dev/null 2>&1 || exit 0
find "${DESTDIR}" -name 'atlantic.ko*' -delete
```

- `version` は mkinitramfs がフックに渡す変数（`/usr/sbin/mkinitramfs:312` の `export version`）
- 版と DKMS 版の有無で限定する理由（codex-04 指摘2）: 復旧用の 6.17.0-35-generic など、他の版の initramfs を作り直したときに中身を変えないため。
  DKMS 版が無いとき（「元に戻す」で DKMS を消した後など）にフックが残っていても、atlantic を消さない
- 試作との違いは無い（(c) は本内容そのもので実施した）

#### (8) `tools/dkms/atlantic-ptpfix/verify_initramfs.sh`（新規、実行権限を付ける）

再起動してよい状態かを確かめる**読み取り専用**のスクリプト。何も変更しない（codex-04 指摘1、codex-05・06 の指摘への対応。経緯は下の「不採用: 復元処理を持つ適用スクリプト」）。

- 使い方: `tools/dkms/atlantic-ptpfix/verify_initramfs.sh precheck`（変更を始める前）/ `… applied`（修正を入れた後）/ `… removed`（元に戻した後）。`/boot/grub/grub.cfg` を読むため、本番の確認は `sudo` で実行する
- `set -u` を使い、各項目の失敗で途中終了しない（`check_atlantic.sh` と同じく、全項目を調べてから判定する）。`set -e` と ERR トラップは使わない
- 項目ごとに `OK: <項目>` または `NG: <項目>: <理由>` を出す。すべて OK なら最後に `OK: 再起動してよい`（`precheck` では `OK: 前提を満たす`）を出して終了コード 0。1 つでも NG なら `NG: 再起動しないこと` を出して終了コード 1（`VERIFY_IMG` を設定したときの試験モードは別。下記）
- 定数: `KVER=7.0.0-44-generic`（確認する initramfs の版。実行中のカーネルの版は問わない）、`IMG=/boot/initrd.img-7.0.0-44-generic`、
  `HOOK_SRC=<スクリプトのディレクトリ>/initramfs-hook`、`HOOK_DST=/etc/initramfs-tools/hooks/atlantic-ptpfix`、`RECOVERY_KVER=6.17.0-35-generic`、`NIC_PCI=0000:07:00.0`、`NVME_PCI=0000:04:00.0`（ルートディスクの NVMe コントローラ。`readlink -f /sys/block/nvme0n1/device/device` が `…/0000:04:00.0` を指すことを 2026-12-08 に確認）
- 試験用の環境変数 `VERIFY_IMG`: 設定されていれば、A4・A5・R3・R4 で調べるイメージを `IMG` の代わりにこれにする（自動テストで、欠落のあるイメージを NG にできることを確かめるため。本番の手順では設定しない）。
  設定されているときは**試験モード**とする（codex-08 指摘）。出力の最初に `注意: VERIFY_IMG=<パス> を調べている（試験用。再起動の判定には使えない）` を出し、
  `OK: 再起動してよい` は出さない: 全項目 OK なら最後に `試験モード: 全項目 OK（再起動の判定には使えない）` を出して終了コード 2、1 つでも NG なら `NG: 再起動しないこと` を出して終了コード 1。
  手順の `… applied && echo "ALL OK"` は終了コード 0 のときだけ進むので、試験モードの結果で `ALL OK` は出ない
- 作業用の一時ディレクトリは `mktemp -d` で作り、`trap … EXIT` で消す
- initramfs の中身は必ず次の 2 つで調べる。どちらも**終了コード 0 を確かめてから**結果を使う（パイプで `grep` に渡して無出力を合格扱いにしない。
  `lsinitramfs` は環境によって途中で終了コード 1 になることがある: codex-04・05 の読み取り専用環境で 938 件中 933 件を出して終了コード 1）
  - 一覧: `lsinitramfs <イメージ> > <一時>/<名前>.lst`
  - modules.dep: `unmkinitramfs <イメージ> <一時>/<名前>` で展開し、`<一時>/<名前>/main/usr/lib/modules/<版>/modules.dep` があること
  - 起動時の姿: イメージは複数の区画（2026-12-08 の両イメージでは `early`、`early2`、`early3`、`main`）に分かれ、モジュールの実体は `early3`、索引（modules.dep・`*.bin`）は `main` にある。
    起動時はすべての区画が 1 つのルートに重ねて展開されるので、展開した区画を名前順に `cp -a <区画>/. <一時>/<名前>.merged/` で 1 つのディレクトリに重ねたものを「起動時の姿」として使う（`main` だけを見ると、モジュールの実体が無いように見える）

**`precheck`**（変更を始める前。何も変更しない。codex-16 指摘1）: 本手順が前提とする aurora2 の構成であることを確かめる。NG があれば手順を始めない（他の PC で誤って実行することを防ぐ）。

| 項目 | OK の条件 |
|------|-----------|
| Q1 版 | `/lib/modules/KVER/modules.dep` と `/boot/vmlinuz-KVER` がある |
| Q2 ルートディスク | `findmnt -n -o SOURCE /` が `/dev/nvme*` で、`lsblk -no PKNAME <その値>` のディスク（例: `nvme0n1`）について `readlink -f /sys/block/<ディスク>/device/device` の末尾が `NVME_PCI`（2026-12-08: `/dev/nvme0n1p2` → `nvme0n1` → `…/0000:04:00.0`） |
| Q3 起動時にネットワークを使わない | 下記「Q3 の条件」の (1)〜(4) をすべて満たす |
| Q4 NIC | `/sys/bus/pci/devices/NIC_PCI/modalias` があり、A2 と同じ `modprobe --show-depends` の出力に `atlantic.ko` を含む |
| Q5 復旧用カーネル | A6 と同じ条件 |

**Q3 の条件**（表から出して箇条書きにした。codex-17・18・19 指摘）:

1. 引数: 現在の引数 `/proc/cmdline` と、`/boot/grub/grub.cfg` の、2 番目の語が `/boot/vmlinuz-KVER` である**すべての** `linux` の行の 3 番目以降の語（既定の先頭項目はタイトルに版名を含まないため、タイトルでは選ばない）のどちらにも、`ip=`、`nfsroot=`、`root=/dev/nfs` が無く、`boot=` があれば `boot=local` だけ（initramfs-tools は `boot=nfs` で NFS 用の起動スクリプトを選びネットワークを構成するため）
2. 次回に選ばれる項目: 生成済みの grub.cfg の `set default=` の行が、`set default="${next_entry}"` と `set default="0"` の 2 種類だけ（`/etc/default/grub` の値ではなく、grub.cfg に書き込まれた値で判定する: 生成スクリプトは `GRUB_DEFAULT` の値を `set default="<値>"` として書き込む。codex-19 指摘）。
   かつ `grub-editenv list` が終了コード 0 で**出力が空**（`next_entry`・`saved_entry` のほか、`initrdfail=1` と `prev_entry` があると GRUB の復旧処理が別の項目を選ぶため、環境ブロックに何も無いことを条件にする。codex-20 指摘）。かつ grub.cfg の最初の `menuentry` のブロック内の `linux` の行の 2 番目の語が `/boot/vmlinuz-KVER`
3. initramfs の設定: `/etc/initramfs-tools/initramfs.conf` と `/etc/initramfs-tools/conf.d/*` に `BOOT=` の行が無いか、あっても `BOOT=local`
4. grub.cfg を読めなければ NG「root で実行すること」

2026-12-08 に確認した事実: `/proc/cmdline` は `BOOT_IMAGE=/boot/vmlinuz-7.0.0-44-generic root=UUID=… ro quiet splash vt.handoff=7`、`/etc/default/grub` は `GRUB_DEFAULT=0`、`grub-editenv list` は終了コード 0 で出力なし、`BOOT=` の行は無い。grub.cfg は root 権限が要るため未照合（実際の `set default=` の行と先頭項目は、適用時の precheck で確かめる）。

**`applied`**（修正を入れた後）:

| 項目 | OK の条件 |
|------|-----------|
| A1 DKMS 版 | `/lib/modules/KVER/updates/dkms/` に `atlantic.ko` または `atlantic.ko.zst` がある |
| A2 実機の PCI ID からの選択 | `modprobe --set-version "$KVER" --show-depends "$(cat /sys/bus/pci/devices/$NIC_PCI/modalias)"` が終了コード 0 で、出力に `/updates/dkms/atlantic.ko` を含む（2026-12-08 に `…/updates/dkms/atlantic.ko.zst` を返すことを確認済み） |
| A3 フック | `HOOK_DST` があり、実行権限があり、`HOOK_SRC` と内容が同じ（`cmp`） |
| A4 参照用イメージとの比較 | 下記「参照用イメージ」を作り（mkinitramfs の終了コード 0）、その一覧と `IMG` の一覧（どちらも終了コード 0）を `sort -u` してから比べ、`IMG` に無いのが `*/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko*` の 1 行だけで、`IMG` にだけある行が無い（atlantic 以外に欠けたファイル・増えたファイルが無い） |
| A5 initramfs の modules.dep と起動に必要なもの | `IMG` の展開が終了コード 0 で、modules.dep があり、`atlantic` を含む行が 0。かつ下記「起動に必要なものの確認」を `IMG`・KVER について満たす |
| A6 復旧用カーネル | `/boot/vmlinuz-RECOVERY_KVER` と `/boot/initrd.img-RECOVERY_KVER` がある。`/boot/grub/grub.cfg` を読めて（読めなければ NG「root で実行すること」）、タイトルに `RECOVERY_KVER` を含み `recovery mode` を含まない `menuentry` のブロック（その行から対応する `}` まで）の中に、先頭の空白を除いて最初の語が `linux` で 2 番目の語が `/boot/vmlinuz-RECOVERY_KVER` に一致する行と、最初の語が `initrd` で 2 番目の語が `/boot/initrd.img-RECOVERY_KVER` に一致する行がある（GRUB 用のパスは `grub-mkrelpath` が返す `/boot/…` の形。codex-16 指摘3・codex-17 指摘。`/boot` はルートと同じファイルシステムで、別パーティションではない: 2026-12-08 に `findmnt /boot` が空であることを確認。grub.cfg の中身は root 権限が要るため未照合）。`/boot/initrd.img-RECOVERY_KVER` の一覧と、`V`=RECOVERY_KVER で作った参照用イメージ（フック無し。作り方は下記）の一覧を `sort -u` して比べ、完全に一致する（復旧用イメージが、フック無しの現在の設定で作るものと同じファイル構成であること。内容が適用前と同一であることまでは判定しない: 適用の手順は `update-initramfs -u -k 7.0.0-44-generic` だけを実行し、6.17.0-35-generic のイメージを作り直さない。2026-12-08 に参照用イメージの一覧 2016 行が現イメージと完全に一致することを確認）。`/boot/initrd.img-RECOVERY_KVER` の一覧（終了コード 0）に `*/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko*` がある。`/boot/initrd.img-RECOVERY_KVER` の展開が終了コード 0 で modules.dep があり、下記「起動に必要なものの確認」を `/boot/initrd.img-RECOVERY_KVER`・RECOVERY_KVER について満たす |

**`removed`**（元に戻した後。6.17.0-35-generic で起動していても使える）:

| 項目 | OK の条件 |
|------|-----------|
| R1 DKMS の登録と配置済みモジュールが無い | 対象版の登録先 `/var/lib/dkms/atlantic-ptpfix/7.0.0-44.44` が無く（パスもシンボリックリンクも無い: `[ ! -e ] && [ ! -L ]`）、`/lib/modules/KVER/updates/dkms/` に `atlantic.ko*` が無い。親の `/var/lib/dkms/atlantic-ptpfix` は見ない（`dkms remove` 後に空のディレクトリが残ることがあるため、codex-08 指摘） |
| R2 フックが無い | `HOOK_DST` が無い |
| R3 参照用イメージとの比較 | 参照用イメージの一覧と `IMG` の一覧（どちらも終了コード 0）を `sort -u` して比べ、完全に一致する（`*/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko*` を含む） |
| R4 initramfs の modules.dep と起動に必要なもの | `IMG` の展開が終了コード 0 で、modules.dep があり、`atlantic` を含む行が 1 以上。かつ下記「起動に必要なものの確認」を `IMG`・KVER について満たす |

**参照用イメージ**（版 `V` を引数に取る。A4・R3 では `V`=KVER、A6 では `V`=RECOVERY_KVER。codex-17 指摘）: 作る前に `/lib/modules/V/modules.dep` があることを確かめ、無ければ作らずに、その参照用イメージを使う項目を NG「/lib/modules/V/modules.dep が無い」とする
（mkinitramfs は modules.dep が無いと `depmod` を実行してホストの `/lib/modules/V` を書き換えるため。読み取り専用を守る。codex-08 指摘。2026-12-08 に 7.0.0-44-generic・6.17.0-35-generic とも存在を確認済み）。
あれば、`/etc/initramfs-tools` を一時ディレクトリに複製し、複製から `hooks/atlantic-ptpfix` を消して、`mkinitramfs -d <複製> -o <一時>/ref-V.img V` で作る（事前確認と生成に同じ `V` を渡す。何も変更しない。root なしで約 3 秒）。
フックが無いときに `update-initramfs` が作るものと同じ内容になる。2026-12-08 に確認した事実:

- フック無しで作った参照用イメージの一覧（2061 行）は、いま起動できている `/boot/initrd.img-7.0.0-44-generic` の一覧と**完全に一致**した（並びも同じ）
- フックありの試作の一覧と参照用イメージの一覧は、そのまま比べるとディレクトリの行の並びと重複が違う（試作では `…/kernel`、`…/kernel/drivers`、`…/net`、`…/ethernet` の行が 2 回出る）。
  `sort -u` してから比べると、違いは `usr/lib/modules/7.0.0-44-generic/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst` の 1 行だけだった

**起動に必要なもの**（codex-07 指摘）: ルートは `/dev/nvme0n1p2`（ext4）。7.0.0-44-generic と 6.17.0-35-generic の設定はどちらも `CONFIG_BLK_DEV_NVME=m`、`CONFIG_NVME_CORE=m`（モジュール）、`CONFIG_EXT4_FS=y`（組み込み）。
いま起動できている両方の initramfs に `kernel/drivers/nvme/host/nvme.ko.zst` と、その依存ファイルがある。A4・R3 の比較で、atlantic 以外のファイル（これらを含む）が欠けていないことを確かめ、A5・A6・R4 で次の「起動に必要なものの確認」により名指しでも確かめる。

**起動に必要なものの確認**（イメージ `X` と版 `V` について。codex-08 指摘）:

1. `X` の一覧（終了コード 0）に `init` の行がある（イメージの `/init`。2026-12-08 に両方の現イメージで `init` の行があることを確認済み）
2. 期待する依存は、検査するイメージではなく**ホストの `/lib/modules/V/modules.dep`**（カーネルのパッケージの全モジュールから作られたもの）から取る（codex-09 指摘: イメージ内の modules.dep はイメージに入ったファイルだけから作られるため、依存ファイルが欠けるとその名前も一覧から消え、欠落を検出できない）。
   ホストの modules.dep が無ければ NG「/lib/modules/V/modules.dep が無い」。ホストの modules.dep に `kernel/drivers/nvme/host/nvme.ko` で始まる行が 1 行ある
3. その行の `nvme.ko…` 自身と、コロンの後ろに並ぶ依存ファイルのすべてが、`X` の一覧に `usr/lib/modules/V/<パス>` の行としてある。
   依存ファイルは名指しせず、行から読む（版によって違うため。2026-12-08 のホストの modules.dep では、7.0.0-44-generic が nvme-core・nvme-keyring・nvme-auth・`kernel/crypto/hkdf.ko.zst` の 4 つ、6.17.0-35-generic が hkdf を除く 3 つ。どちらも現イメージの一覧にすべてある）
4. `X` の起動時の姿の `usr/lib/modules/V/` に `modules.dep.bin` と `modules.alias.bin` があり、空でない（kmod が起動時に使う索引。codex-10 指摘）
5. `X` 自身の索引で、実機の NVMe コントローラから nvme とその依存がすべて解決される（codex-10 指摘）:
   `modprobe -C <X の設定> -d <X の起動時の姿> --set-version V --show-depends "$(cat /sys/bus/pci/devices/$NVME_PCI/modalias)"` について、
   終了コード 0、**かつ標準エラーが空**、かつ出力の `insmod <パス>` の行のパスを `<X の起動時の姿>/lib/modules/V/` からの相対にした集合が、手順 2・3 でホストの modules.dep から求めた集合（nvme.ko 自身と依存のすべて）と一致し、そのパスのファイルがすべて存在する。
   標準エラーまで見る理由: 依存ファイルが欠けていても modprobe は `ERROR: … kmod_module_parse_depline() … No such file or directory` を標準エラーに出すだけで終了コード 0 を返す（2026-12-08 に実イメージから nvme-auth を消して確認）。
   2026-12-08 に確かめた事実（両イメージの起動時の姿で実施）:
   - 7.0.0-44-generic: hkdf・nvme-auth・nvme-keyring・nvme-core・nvme の 5 行、6.17.0-35-generic: hkdf を除く 4 行が出て、終了コード 0、標準エラーは空
   - 7.0.0-44-generic の起動時の姿から `modules.alias.bin` を除くと、終了コード 1（`FATAL: Module pci:v0000144D… not found`）
   - `modules.dep.bin` を除いても終了コード 0 で解決される（kmod がテキストの modules.dep を使う）。このため `.bin` の有無は手順 4 で別に確かめる
   - `main` 区画だけを `-d` に与えると、モジュールの実体が無いため標準エラーに上記の ERROR が出る（区画を重ねる理由）
   - `modules.dep.bin` を除いても解決される点は、kmod の説明書（テキストの索引は使わない旨）と異なるが、上記のとおり実験での挙動である。判定は手順 4 で `.bin` の存在を別に確かめるので、この挙動に依存しない

   **`<X の設定>`**（codex-11 指摘）: `modprobe -d` はモジュールを探す場所だけを切り替え、設定（blacklist など）はホストの `/etc/modprobe.d` などから読む。起動時にはイメージ内の設定が使われるので、イメージ内の設定を `-C` で渡す。
   `-C` は 1 つのパスしか取らないため、起動時の姿の `usr/lib/modprobe.d`、`etc/modprobe.d` の順に（kmod では同名のファイルは `/etc` が優先されるので、後から上書きする）`*.conf` を 1 つの一時ディレクトリへ集め、そのディレクトリを渡す
   （両イメージにあるのはこの 2 つだけ。`lib` は `usr/lib` へのリンク。`run/modprobe.d` と `usr/local/lib/modprobe.d` は無い。2026-12-08 に確認）。
   集めるときはリンクをイメージ内で解決し、参照先の内容を通常のファイルとしてコピーする（codex-12 指摘。リンクのまま移すと、相対リンクは切れるかホストを指す）:
   - 最初に、設定ディレクトリ自体を確かめる（codex-14 指摘。ディレクトリがイメージの外の空のディレクトリを指すと、`*.conf` が 0 件になり下の確認が一度も働かないため）:
     `usr/lib/modprobe.d` と `etc/modprobe.d` は、それぞれ `readlink -f` で正規化した結果が正規化したルートの下にあり、ディレクトリ（`[ -d ]`）として存在すること。
     どちらかが無い・外を指す・ディレクトリでなければ、`*.conf` の件数にかかわらず NG。
     kmod が読むその他の場所 `run/modprobe.d`、`usr/local/lib/modprobe.d`、`lib/modprobe.d`（`lib` が `usr/lib` へのリンクで、正規化すると `usr/lib/modprobe.d` と同じになる場合を除く）が起動時の姿に存在すれば（`[ -e ] || [ -L ]`）、想定外の設定場所として NG（両イメージに無いことは 2026-12-08 に確認済み）
   - 次に、両ディレクトリの `*.conf` の**すべて**（リンクかどうかを問わない）について、`readlink -f` で正規化した結果が、`readlink -f <X の起動時の姿>` で正規化したルートの下にあり、通常ファイル（`[ -f ]`）として存在することを確かめる。
     途中のディレクトリがリンクの場合（例: `etc/modprobe.d` 自体がホストの `/usr/lib/modprobe.d` を指す）も、正規化した結果が外になるので検出できる（codex-13 指摘）。外を指すか参照先が無ければ NG「イメージ内の modprobe 設定のリンクを解決できない」
   - そのうえで、起動時の姿の中のファイルを `cp -L` でコピーする（相対リンクは起動時の姿の中で解決される）。コピー後の一時ディレクトリにリンクが 0 個であることを確かめる
   2026-12-08 に両イメージの起動時の姿で確かめた事実:
   - 設定は `etc/modprobe.d` 15 個、`usr/lib/modprobe.d` 7 個。リンクは `etc/modprobe.d/blacklist-oss.conf -> ../../usr/lib/linux-sound-base/noOSS.modprobe.conf` の 1 つで、起動時の姿の中の `usr/lib/linux-sound-base/noOSS.modprobe.conf` に解決され、`cp -L` 後のリンクは 0 個
   - この設定を渡すと 7.0.0-44-generic は 5 行、6.17.0-35-generic は 4 行が出る
   - `blacklist nvme` の設定を加えると、**終了コード 0・標準エラーは空のまま出力が 0 行**になる（期待集合と一致しないので NG になる）。リンクの参照先（`noOSS.modprobe.conf`）に `blacklist nvme` を加えた場合も、6.17.0-35-generic で 0 行になることを確かめた
   カーネルのコマンドライン（`modprobe.blacklist=`）は GRUB の設定で、イメージの中身ではないため本確認の対象外とする（本 PC の `/proc/cmdline` に `modprobe.blacklist` は無い）

**DKMS の登録の有無の判定**（codex-06・07 の指摘）: `dkms status` は照会に失敗しても終了コード 0 で何かを出力することがあり（codex-07 が読み取り専用環境で再現）、出力の有無では判定できない。
登録の有無は、DKMS の登録先 `/var/lib/dkms/atlantic-ptpfix/7.0.0-44.44`（`/usr/sbin/dkms` の既定 `dkms_tree="/var/lib/dkms"`。`/etc/dkms/framework.conf` に上書きは無い。2026-12-08 に確認）の有無で判定する。
この判定は (8) の R1 でだけ使う。手順（README）では使わない: 手順は登録の有無で分岐せず、どの状態からでも同じ結果になる掃除（README の「元に戻す」段階 1）を使う（下記「やり直しの範囲」）

**やり直しの範囲**（codex-08 指摘1。行き詰まり検出による見直し）:

- DKMS の操作（`dkms add` / `build` / `install` / `remove`）そのものは、途中の状態によって再実行の結果が変わる（登録済みで `add` が失敗する、`add` が版ディレクトリを作って `source` を作る前に止まると `remove` が終了コード 3 で拒否する、など。codex-08・09 指摘）。
  そこで DKMS の段階は、`dkms` コマンドの再実行に頼らず、**どの途中状態からでも同じ最終状態にする掃除**（README の「元に戻す」段階 1）を起点にする:
  - 「元に戻す」段階 1 は、`dkms remove` を試みた後（終了コードは問わない）、`/var/lib/dkms/atlantic-ptpfix` 全体・`/usr/src/atlantic-ptpfix-7.0.0-44.44`・`/lib/modules/KVER/updates/dkms/atlantic.ko*` を消し、`depmod -a KVER` で modules.dep を作り直す。
    `rm -rf` / `rm -f` / `depmod -a` は何度実行しても同じ結果になるので、途中で失敗しても段階 1 の先頭から実行し直せる
  - インストールの段階 1 で失敗したら、「元に戻す」段階 1 で `DKMS CLEAN` を出してから、インストールの段階 1 の先頭から実行し直す
- 途中状態ごとの掃除の結果（どれも R1 を満たす状態になる）:

  | 止まった位置 | 残っているもの | 「元に戻す」段階 1 の結果 |
  |--------------|----------------|----------------------------|
  | `cp -r` の途中・後 | `/usr/src/atlantic-ptpfix-7.0.0-44.44`（一部または全部） | `dkms remove` は終了コード 3。`rm -rf` がソースを消す |
  | `dkms add` の途中（版ディレクトリはあるが `source` が無い） | `/var/lib/dkms/atlantic-ptpfix/7.0.0-44.44`、ソース | `dkms remove` は終了コード 3。`rm -rf` が登録先とソースを消す |
  | `dkms add` の後・`build` の途中や後 | 登録先（`source` あり、ビルド結果の有無は問わない）、ソース | `dkms remove` が登録を消す（失敗しても `rm -rf` が消す） |
  | `dkms install` の途中・後 | 上記に加え `updates/dkms/atlantic.ko*`、`kernel-7.0.0-44-generic-x86_64` のリンク | `dkms remove` が消す（失敗しても `rm -rf` と `rm -f` が消し、`depmod -a` が modules.dep を作り直す） |

- 手で消してよい根拠（2026-12-08 に確認）: `/var/lib/dkms/atlantic-ptpfix` は本モジュール専用で、中身は `7.0.0-44.44/`（`source` リンクと `7.0.0-44-generic/`）と `kernel-7.0.0-44-generic-x86_64` のリンクだけ。
  `original_module/` は無い（Ubuntu の dkms 3.0.11 は `updates/dkms` へ入れるとき in-tree 版を退避しない。`/usr/sbin/dkms:1285-1296` の `debian* | ubuntu*` の分岐。in-tree 版 `kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst` は残っている）。
  したがって手で消しても失うものは無い。万一 `original_module/` があれば、掃除の手順は `dkms remove` を含めて何も実行せずに止まる（確認を最初に置く）。6.17.0-35-generic には修正版を配置していない（`BUILD_EXCLUSIVE_KERNEL`。`/lib/modules/6.17.0-35-generic/updates/dkms/` に atlantic は無い）
- initramfs の段階（フックの配置または削除 → `update-initramfs -u -k KVER` → `apt-mark hold`/`unhold` → 自動起動の設定 → `verify_initramfs.sh`）のコマンドも、どれも何度実行しても同じ結果になる（下記「不採用」の項で確認した事実）
- 再起動してよいかは、常に (8) が `OK: 再起動してよい`（終了コード 0）を出したかで決める

**不採用: 復元処理を持つ適用スクリプト**（codex-04 の修正案に沿って一度設計した `initramfs_hook.sh install/remove`）

変更前の initramfs とフックを保存し、失敗したら戻す処理を設計したが、codex-05・06 で続けて穴が見つかった（`set -e` と ERR トラップが関数内の失敗で働かない、保存の残りの確認が再実行の分岐より後にある、途中で失敗した手順を先頭からやり直せない、など）。
CLAUDE.md の「行き詰まり検出」に従い、前提から見直した:

- 7.0.0-44-generic の initramfs が作り直しの途中で壊れても、**再起動しなければ害は無い**。再起動の前に (8) で確かめれば足りる
- 万一壊れた状態で再起動しても、手順は 6.17.0-35-generic の initramfs を作り直さず、フックも 7.0.0-44-generic 以外では何もしないので、GRUB から 6.17.0-35-generic で起動して直せる（復旧経路の構成は A6 で事前に確かめる）
- initramfs の段階で使うコマンドは、どれもやり直して安全である（2026-12-08 に確認。DKMS の段階は上記「やり直しの範囲」の掃除で扱う）:
  - `install -m 0755 … HOOK_DST` / `rm -f HOOK_DST` / `rm -rf /usr/src/…`: 何度実行しても同じ結果になる
  - `update-initramfs -u -k KVER`: `-k` で版を指定すると、イメージがあるかどうかを確かめずに作り直す（`/usr/sbin/update-initramfs` の `update()`。`/etc/initramfs-tools/update-initramfs.conf` は `update_initramfs=yes`、`backup_initramfs=no`）。
    実行中のカーネルの版とも関係しない
  - `apt-mark hold` / `unhold`: 既にその状態なら「すでに保留に設定されています」「すでに保留されていません」と出して終了コード 0（root なしで実行して確認）
  - `dkms remove` は登録が無いと終了コード 3 になり、単独ではやり直して安全とは言えない。このため DKMS の段階は `dkms remove` の結果に頼らない掃除で扱う（上記「やり直しの範囲」）
- したがって、手順を「DKMS の段階で失敗したら掃除してから段階の先頭へ戻る。initramfs の段階はやり直して安全なコマンドを `&&` でつなぎ、最後に (8) で確かめ、`ALL OK` が出たときだけ再起動する」形にすれば、保存と復元の処理は要らない

#### (4) `tools/dkms/atlantic-ptpfix/README.md`（変更）

1. 「インストール」の節を次に置き換える。DKMS の段階（段階 1）は 1 コマンドずつ実行し、失敗したら「元に戻す」段階 1 で掃除してから段階 1 の先頭に戻る。initramfs の段階（段階 2）は、途中で失敗しても原因を直して段階 2 の先頭から実行し直してよい（(8) の「不採用」の項と「やり直しの範囲」を参照）:

   > **対象は開発機 aurora2 だけ**（ルートディスク・PCI アドレス・復旧用カーネルを aurora2 の値で固定している）。他の PC では実行しない。
   >
   > リポジトリのルート（`~/git/SynchroCap`）で、通常のターミナルから実行する。先に「ソースの準備」を済ませておく。
   >
   > **段階 0: 前提の確認**: `sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh precheck` が `OK: 再起動してよい` ではなく `OK: 前提を満たす`（終了コード 0）を出すことを確かめる。NG なら以降を実行しない
   >
   > **段階 1: DKMS への登録**（1 行ずつ実行する。エラーが出たら、「元に戻す」の段階 1 を実行して `DKMS CLEAN` が出ることを確かめ、原因を直してからこの段階 1 の先頭から実行し直す）
   >
   > ```bash
   > sudo cp -r /tmp/atlantic-ptpfix-7.0.0-44.44 /usr/src/atlantic-ptpfix-7.0.0-44.44
   > sudo dkms add -m atlantic-ptpfix -v 7.0.0-44.44
   > sudo dkms build -m atlantic-ptpfix -v 7.0.0-44.44
   > sudo dkms install -m atlantic-ptpfix -v 7.0.0-44.44
   > ```
   >
   > **段階 2: initramfs とカーネルの固定**（`ALL OK` が出なければ、原因を直して段階 2 の先頭から実行し直す）
   >
   > ```bash
   > sudo install -m 0755 tools/dkms/atlantic-ptpfix/initramfs-hook /etc/initramfs-tools/hooks/atlantic-ptpfix \
   >   && sudo update-initramfs -u -k 7.0.0-44-generic \
   >   && sudo apt-mark hold linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04 \
   >        linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic \
   >        linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44 \
   >        linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic \
   >   && mkdir -p ~/.config/autostart \
   >   && sed "s#@REPO@#$(git rev-parse --show-toplevel)#" tools/dkms/atlantic-ptpfix/atlantic-ptpfix-check.desktop \
   >        > ~/.config/autostart/atlantic-ptpfix-check.desktop \
   >   && sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh applied \
   >   && echo "ALL OK"
   > ```
   >
   > **段階 3**: `ALL OK` が出たときだけ `sudo reboot` する。出なかったときは再起動しない。

   既存の「`apt-mark hold` の対象の選び方」「autostart は sudo なし」の説明は残す。「`update-initramfs` が要る理由」の段落は次に置き換える:

   > フック（`initramfs-hook`）が要る理由: initramfs-tools はネットワークのドライバを `kernel/drivers/net/ethernet` からディレクトリ単位でコピーするため、`update-initramfs` だけでは in-tree 版の atlantic が initramfs に入り、起動時に先に読み込まれる。フックは 7.0.0-44-generic の initramfs から atlantic を外す。起動後はルートファイルシステムから修正版が読み込まれる。この PC は initramfs の段階でネットワークを使わない（ルートは内蔵 NVMe）。`verify_initramfs.sh applied` は、再起動の前に initramfs と復旧用カーネルの状態を確かめる（何も変更しない）。

2. 「確認」の `lsinitramfs` の項目を次に置き換える:

   > `sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh applied` が `OK: 再起動してよい` を出す（initramfs の一覧と modules.dep を最後まで読めたうえで atlantic が無いこと、他に欠けたファイルが無いこと、復旧用カーネルの状態を含む）

3. 「元に戻す」の節を次に置き換える。7.0.0-44-generic・6.17.0-35-generic のどちらで起動していても実行できる:

   > **段階 1: DKMS からの削除**（DKMS がどの途中状態でも同じ結果になる。`DKMS CLEAN` が出なければ、原因を直して段階 1 の先頭から実行し直す）
   >
   > ```bash
   > if [ -e /var/lib/dkms/atlantic-ptpfix/original_module ]; then
   >   echo "NG: original_module がある。何も消さずに止める（調べる）"
   > else
   >   sudo dkms remove -m atlantic-ptpfix -v 7.0.0-44.44 --all; echo "dkms remove の終了コード: $?（0 でも 3 でもよい）"
   >   sudo rm -rf /var/lib/dkms/atlantic-ptpfix /usr/src/atlantic-ptpfix-7.0.0-44.44 \
   >     && sudo rm -f /lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko /lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko.zst \
   >     && sudo depmod -a 7.0.0-44-generic \
   >     && echo "DKMS CLEAN"
   > fi
   > ```
   >
   > 最初に `/var/lib/dkms/atlantic-ptpfix/original_module`（DKMS が元のモジュールを退避した場所）の有無を確かめ、あれば `dkms remove` を含めて何も実行しない（`dkms remove` は退避物を戻した後に消す分岐を持つため、その前に止める。codex-10 指摘）。本 PC では退避は起きない（下記）ので、止まったら調べる。
   > 退避物が無ければ、`dkms remove` で正常な登録を消す。登録が無い・途中で止まった登録（終了コード 3 など）でも、続く行が残りを消すので、そこで止めなくてよい。
   > 続く行は、DKMS の登録先（`/var/lib/dkms/atlantic-ptpfix` 全体）、ソース、配置済みの修正版を消し、modules.dep を作り直す（in-tree 版が選ばれるようになる）。
   >
   > **段階 2: initramfs と固定の解除**（`ALL OK` が出なければ、原因を直して段階 2 の先頭から実行し直す）
   >
   > ```bash
   > sudo rm -f /etc/initramfs-tools/hooks/atlantic-ptpfix \
   >   && sudo update-initramfs -u -k 7.0.0-44-generic \
   >   && sudo apt-mark unhold linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04 \
   >        linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic \
   >        linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44 \
   >        linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic \
   >   && rm -f ~/.config/autostart/atlantic-ptpfix-check.desktop \
   >   && sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh removed \
   >   && echo "ALL OK"
   > ```
   >
   > **段階 3**: `ALL OK` が出たときだけ `sudo reboot` する。

   `update-initramfs -u -k 7.0.0-44-generic` は、7.0.0-44-generic のイメージが壊れていても無くても作り直す（(8) の「不採用」の項）。

4. 「確認」の後ろに次の節を加える:

   > ## 起動に問題が出たとき
   >
   > GRUB のメニュー（起動時に 5 秒表示）で「Advanced options for Ubuntu」から 6.17.0-35-generic を選んで起動し、「元に戻す」を実行する。
   > フックは 7.0.0-44-generic 以外の initramfs を変えないので、6.17.0-35-generic は修正前と同じ構成で起動する。`verify_initramfs.sh applied` は、再起動の前に 6.17.0-35-generic のメニュー項目と initramfs があることを確かめている。

   根拠: `/etc/default/grub` は `GRUB_TIMEOUT_STYLE=menu`、`GRUB_TIMEOUT=5`。`/boot` に `vmlinuz-6.17.0-35-generic` と `initrd.img-6.17.0-35-generic` がある。起動 -3 は 6.17.0-35-generic で、10 Gb/s のリンクまで確立している（codex-05 で照合）。
   「Advanced options for Ubuntu」は Ubuntu の標準のメニュー名で、`/boot/grub/grub.cfg` は root でしか読めないため、実物の表記は未確認。メニュー項目の有無は (8) の A6（`sudo` で実行）で確かめる

### 開発機への適用（イテレーション1のインストール済みの状態から）

DKMS の登録・カーネルの固定・autostart は済んでいるので、ユーザーが通常のターミナルでリポジトリのルートから次を実行する（initramfs の段階だけなので、途中で失敗したら原因を直して先頭から実行し直してよい）:

```bash
sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh precheck \
  && sudo install -m 0755 tools/dkms/atlantic-ptpfix/initramfs-hook /etc/initramfs-tools/hooks/atlantic-ptpfix \
  && sudo update-initramfs -u -k 7.0.0-44-generic \
  && sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh applied \
  && echo "ALL OK"
```

最後に `ALL OK` が出たときだけ、同じコマンドをもう一度実行し、再び `ALL OK` が出ること（やり直しても壊れないこと）を確かめてから `sudo reboot` する。

### 変更しないファイル

| ファイル | 理由 |
|---------|------|
| パッチ、`dkms.conf`、`fetch_source.sh`、`atlantic-ptpfix-check.desktop` | 問題はインストール手順にあり、これらは正しく動いた |
| `check_atlantic.sh` | 項目 3（srcversion の一致）で今回の事象を検出できた。initramfs の中身を別に調べる項目は足さない（再起動の前の確認は (8) が行う） |
| `/etc/initramfs-tools/initramfs.conf`（`MODULES=most`） | `MODULES=dep` などに変えると、atlantic 以外のモジュールの選び方も変わり、影響範囲が広い |

`analysis/phc2sys_stats.py` は判定基準 C1・C2 の集計に使う確認用の道具で、連続性・定常標本の充足・判定可能性・C1 違反の観測の出力を加えた（下記 1.5、codex-04 指摘4、codex-05・06 の指摘）。

### 修正が設計書に沿っているか

アプリの設計書の範囲外（イテレーション1と同じ）。完了時の `README.md`（ルート）・`docs/TECH_STACK.md`・`CLAUDE.md` の追記内容はイテレーション1 §1.3 のとおり（イテレーション2 で、ルート README の注記と TECH_STACK の行を「開発機 aurora2 専用」に限定する修正をイテレーション1 の該当箇所へ反映済み）。

## 1.4 影響範囲（イテレーション2）

### 他の機能への影響

| 対象 | 影響 | 評価 |
|------|------|------|
| 起動（initramfs の段階） | 7.0.0-44-generic の initramfs から atlantic が無くなる。この段階での NIC の probe（毎回失敗していた）が起きなくなる | (e) によりこの段階でネットワークは使わない。影響なし |
| NIC・PTP が使えるようになる時刻 | 変わらない見込み（成功している probe はもともとルートファイルシステムに切り替わった後） | 手動テストのフェーズ1で P1-3〜P1-8 により確認 |
| ptp4l-gm / phc2sys-gm | `After=network-online.target` で起動する。`network-online.target` は enp7s0 だけを待つものではないので、NIC の遅れはサービスの起動では吸収されない可能性がある | P1-6〜P1-8 で GM 移行と s2 到達の時刻、サービスの再起動回数を確認する |
| 他のカーネル（6.17.0-35-generic など）の initramfs | 変わらない（フックは 7.0.0-44-generic 以外では何もしない） | 影響なし |

### リグレッションリスク

- **イテレーション1 §1.4 の誤りの訂正**: 「起動時に in-tree 版が読み込まれる: initramfs を更新しないと起きる」は誤りで、`update-initramfs` を実行しても起きる。本イテレーションのフックで防ぐ
- **作り直しの失敗に気づかず再起動する**: 手順は `&&` でつなぎ、最後に (8) で initramfs の一覧と modules.dep を最後まで読めたこと、atlantic が無いこと、復旧用カーネルの状態を確かめる。`ALL OK` が出たときだけ人が再起動する
- **途中で失敗した手順をやり直せない**: initramfs の段階はコマンドがやり直して安全なので、段階の先頭から実行し直す。DKMS の段階は、どの途中状態からでも同じ結果になる掃除（「元に戻す」段階 1）をしてから段階の先頭に戻る（(8) の「やり直しの範囲」）
- **7.0.0-44-generic の initramfs が壊れたまま再起動してしまう**: 手順を守れば起きないが、起きても 6.17.0-35-generic で起動して「元に戻す」を実行できる（A6 で事前に確かめる。「元に戻す」は実行中の版を問わない）
- **起動時に NIC・PTP が使えない、または遅れる**: (f) の見込みが外れた場合に起きうる。フェーズ1の P1-3〜P1-8 で検出する。起きた場合は `sudo modprobe atlantic` で読み込めるかを調べ、
  investigation.md にイテレーション3として記録する。起動自体はできる（(e)）。必要なら 6.17.0-35-generic で起動して元に戻す
- **フックの消し忘れ**: DKMS 版が無ければフックは何もしないので、initramfs の中身は元どおりになる

## 1.5 確認方法（イテレーション2）

### 自動テスト

- `sh -n tools/dkms/atlantic-ptpfix/initramfs-hook` と `bash -n tools/dkms/atlantic-ptpfix/verify_initramfs.sh` が通ること、両方に実行権限があること（shellcheck が入っていれば実行する）
- (c) と同じ手順で、リポジトリの `initramfs-hook` を一時ディレクトリの複製に置き、`mkinitramfs -d <複製> -o <一時>/<版>.img <版>` を root なしで 7.0.0-44-generic と 6.17.0-35-generic について実行する。
  それぞれ mkinitramfs と `lsinitramfs` の終了コードが 0 であることを確かめたうえで、次を確認する:
  - 7.0.0-44-generic: `/boot/initrd.img-7.0.0-44-generic` の一覧と比べ、`.ko` の行で消えたのが `*/aquantia/atlantic/atlantic.ko*` の 1 行だけ、増えた行が無い
  - 6.17.0-35-generic: `/boot/initrd.img-6.17.0-35-generic` の一覧と `.ko` の行が同じ（atlantic を含む）
- `verify_initramfs.sh` を、適用前の今の開発機（DKMS は登録済み、フックは無い、initramfs には in-tree 版の atlantic がある）で root なしで実行し、次を確かめる（読み取り専用なので root なしでも動き、何も変えない）:
  - `applied`: 終了コード 1。NG は A3（フックが無い）、A4（参照用イメージと同じで atlantic が欠けていない）、A5（modules.dep に atlantic がある）、A6（root でないので grub.cfg を読めない）。A1・A2 は OK
  - `removed`: 終了コード 1。NG は R1（DKMS の登録 `/var/lib/dkms/atlantic-ptpfix/7.0.0-44.44` と配置済みモジュールがある）。R2・R3・R4 は OK
  - どちらも、実行の前後で `/lib/modules/7.0.0-44-generic/modules.dep` の更新時刻と `sha256sum` が変わらないこと（ホストを書き換えない）
- 試験モード（`VERIFY_IMG`。既定は `IMG`。本番の手順では使わない）で、起動に必要なものの欠落を検出できること。参照用イメージと同じ作り方で、複製した設定に次のフックを置いて試験用イメージを作り、`VERIFY_IMG` に与えて `applied` を実行する:
  - リポジトリの `initramfs-hook` だけ: A4・A5 は OK。出力に `OK: 再起動してよい` が無く、`試験モード` の行がある。終了コード 2（A3・A6 など、イメージ以外の項目で NG があれば 1。その場合も `OK: 再起動してよい` が無いこと）
  - `initramfs-hook` と「`nvme.ko*` も消すフック」: A4・A5 が NG、終了コード 1
  - `initramfs-hook` と「`nvme-auth.ko*` も消すフック」（依存ファイルだけの欠落。イメージ内の modules.dep からは nvme-auth の名前も消える）: A4・A5 が NG（A5 はホストの modules.dep から期待した nvme-auth が一覧に無いため）、終了コード 1
- 起動に必要なものの確認の手順 4・5 が、索引の欠落を検出できること: 7.0.0-44-generic と 6.17.0-35-generic の現イメージの起動時の姿は OK。起動時の姿の複製から `modules.alias.bin` を消したもの、`modules.dep.bin` を消したもの、`kernel/drivers/nvme/common/nvme-auth.ko*` だけを消したもの（索引は元のまま）を与えると、それぞれ NG になること
  （確認処理を、起動時の姿のディレクトリ・一覧・版を引数に取る関数として切り出して試す）。
  また、起動時の姿の複製の `etc/modprobe.d/` に `blacklist nvme` の設定ファイルだけを加えたもの（索引とモジュールは元のまま）を与えると NG になること（ホストの設定ではなくイメージ内の設定で判定していることの確認）。
  起動時の姿の複製で、リンクの参照先 `usr/lib/linux-sound-base/noOSS.modprobe.conf` に `blacklist nvme` を加えたものも NG になること。次の 3 つは、リンクを解決できない NG になること:
  `etc/modprobe.d/` に起動時の姿の外を指す絶対パスのリンク（参照先が無いもの。例: `/nonexistent/x.conf`）を加えたもの、
  `etc/modprobe.d/` に起動時の姿の外の実在するファイルを指すリンク（例: 試験用の一時ディレクトリに置いた `blacklist nvme` のファイル）を加えたもの、
  `etc/modprobe.d` ディレクトリ自体を、起動時の姿の外の実在するディレクトリ（`*.conf` を含む試験用の一時ディレクトリ）を指すリンクに置き換えたもの。
  さらに、`etc/modprobe.d` ディレクトリ自体を、起動時の姿の外の**空の**ディレクトリを指すリンクに置き換えたもの、`etc/modprobe.d` を削除したもの、`run/modprobe.d` を作ったものも NG になること
- A6 の依存確認が、検査するイメージ自身の modules.dep に頼らないこと: 6.17.0-35-generic について、「`nvme-auth.ko*` も消すフック」だけを置いて作った試験用イメージを A6 の起動に必要なものの確認に与えると NG になること（確認処理を関数として切り出し、イメージと版を引数で渡して試す）
- 「元に戻す」段階 1 の掃除（README）が途中状態から R1 を満たすことは、root が要るため自動テストでは扱わない。手順どおりの状態の表と根拠は (8) の「やり直しの範囲」に記録した
- 参照用イメージを作る前の modules.dep の確認: 関数として切り出し、存在しない版の名前（例: `0.0.0-test`）を与えると、mkinitramfs を呼ばずに NG を返すこと
- `analysis/phc2sys_stats.py`（2026-12-08 に確認済み）:
  - ベースライン（`--min-span 0`）: C1 違反を観測「あり」（ジャンプ 39、|offset| ≥ 1 s が 78）。連続性は OK。定常標本の充足は NG（0.797。ジャンプ前後の除外が多いため）で、判定可能性は「不可」・終了コード 2。ベースラインは判定の対象ではなく、数値の参照にだけ使う
  - 標本 3 行の間に約 6 時間の空白を入れたログ: 連続性 NG（(c) 最大間隔 21600 秒、(d) 比 0.000）、判定可能性「不可」、終了コード 2
  - 6 時間・21601 標本で s2 が 1 標本だけのログ: 連続性は OK、定常標本の充足が NG（0.000）、判定可能性「不可」、終了コード 2
  - 空のログ: 「phc2sys の標本が無い」「判定可能性: 不可」、終了コード 2（例外で止まらない）
  - ジャンプの行が 1 行だけのログ: ジャンプ回数 1、C1 違反を観測「あり」を出してから「標本が無い」で終了コード 2
  - |offset| = 4294967319 ns の標本を含む 2 標本のログ: |offset| ≥ 1 s が 1、C1 違反を観測「あり」
- 既存テストのリグレッション確認: `micromamba run -n SynchroCap pytest -v` を全件実行し、`tests/results/bug-010_test_result.txt` を上書き保存する

### 手動テスト

イテレーション1 §1.5 の手順を、次のとおり変えて使う。

**手順 1（適用）**: 上記「開発機への適用」を実行する（2 回目の実行で再び `ALL OK` が出ることも確かめる）。`ALL OK` が出なければ再起動せず、出力を記録して中断する。

**手順 2（フェーズ1の判定）**: 再起動後、次の P1-1〜P1-9 をすべて満たせばフェーズ1を合格とし、フェーズ2（手順 3 以降）に進む。1 つでも満たさなければ不合格として中断する（codex-04 指摘3）。
時刻はすべて `journalctl -b -o short-monotonic`（起動からの秒）で読む。

閾値の根拠（直近 4 回の起動、修正前の構成。2026-12-08 に `journalctl -b <n> -o short-monotonic` で確認）:

| 起動 | `enp7s0: renamed from eth0` | `enp7s0: atlantic: link change old 0 new 10000` | ptp4l `assuming the grand master role`（初回） | phc2sys の初回の s2 |
|------|------|------|------|------|
| 0 | 7.02 | 12.55 | 19.29 | 22.74 |
| -1 | 6.96 | 12.45 | 20.13 | 23.64 |
| -2 | 8.02 | 14.16 | 22.08 | 25.38 |
| -3 | 4.25 | 9.73 | 17.16 | 20.90 |
| 最大 | 8.02 | 14.16 | 22.08 | 25.38 |

閾値は各列の最大の 2 倍（4 回の最大 ÷ 最小は列ごとに 1.21〜1.89 倍。これを超える 2 倍を、遅延とみなす境目とする）。

| ID | 確認 | 合格ライン |
|----|------|-----------|
| P1-1 | 改訂後の README「確認」の項目: `dkms status`、`modinfo -n`、srcversion の一致、`sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh applied` が `OK: 再起動してよい`（終了コード 0。README の改訂 2 項と同じ。`lsinitramfs` の目視では代えない。codex-16 指摘2）、`apt-mark showhold` の 11 パッケージ、`check_atlantic.sh` が `OK` | すべて満たす。ログイン時に自己チェックの通知が出ない |
| P1-2 | `journalctl -b -k` に `atlantic … probe with driver atlantic failed` が出ても、その後に P1-3 を満たす | （記録のみ。初回 probe の失敗の有無を記録する） |
| P1-3 | `enp7s0: renamed from eth0` の時刻 | 16.04 秒以内 |
| P1-4 | `enp7s0: atlantic: link change old 0 new 10000` の時刻、および `cat /sys/class/net/enp7s0/speed` | 28.32 秒以内、かつ `10000` |
| P1-5 | PHC の認識: `ethtool -T enp7s0` の `PTP Hardware Clock:` の番号 N について、`/sys/class/ptp/ptpN/clock_name` が `atlantic ptp` で、`/sys/class/ptp/ptpN/device` が enp7s0 を指す | 満たす |
| P1-6 | ptp4l-gm の `port 1 (enp7s0): assuming the grand master role` の初回の時刻 | 44.16 秒以内 |
| P1-7 | phc2sys-gm の初回の ` s2 ` 標本の時刻 | 50.76 秒以内 |
| P1-8 | `systemctl show -p NRestarts ptp4l-gm phc2sys-gm` と `systemctl is-active ptp4l-gm phc2sys-gm` | 両サービスとも `NRestarts=0` かつ `active` |
| P1-9 | `ip link show enp7s0` | `state UP` |

**手順 3〜6（フェーズ2）**: イテレーション1のとおり。ただし判定基準 C1・C2 に次の前提条件を加える（codex-04 指摘4）:

- ログは `journalctl -b -u phc2sys-gm --no-pager -o short-iso` で取得する（`-o cat` は不可。プロセス ID と systemd の行を判定に使うため）
- `analysis/phc2sys_stats.py` の既定値（`--warmup 300 --exclude 30 --max-gap 5 --min-ratio 0.95 --min-span 21600 --min-steady-ratio 0.90`）で、
  出力の `C1・C2 の判定可能性:` が `可`（終了コード 0）であること。`可` は、`連続性:` が `OK` で、かつ `定常標本の充足:` が `OK` のとき（codex-05 指摘4）。
  定常標本の充足は、定常標本数 / (期間 − 300 秒) が 0.90 以上（修正が効いてジャンプが無ければ、s2 の標本数 / 期間はベースラインの 0.986 に近くなる見込み）。
  連続性の内訳: (a) phc2sys のプロセス ID が 1 つ（サービスの再起動が無い）、(b) 最初の標本後に phc2sys-gm.service の起動・停止の行が無い、
  (c) 標本間隔の最大が 5 秒以下（ベースラインは 1.03 秒）、(d) 標本数 / 期間が 0.95 以上（ベースラインは 0.986）、(e) 期間が 21600 秒（6 時間）以上
- 判定可能性が `不可`（終了コード 2）の場合は C1・C2 を判定しない（合格にも不合格にもしない）。原因（再起動、サービス再始動、ログの欠落、s2 に入らない時間が長い）を実験ログに記録する。フェーズ2全体の結果と再測定の要否は、下記「フェーズ2の測定区間と再測定」の手順と判定の優先順位で決める（ここでは再測定しない。codex-20 指摘）。
  ただし、出力の `C1 違反を観測:` が `あり`（"clock jumped forward" が 1 回以上、または |offset| ≥ 1 s の標本が 1 以上）なら、判定可能性によらず C1 は不合格とする
  （ジャンプが起きた事実は、測定が途切れていても変わらない。phc2sys の起動直後のオフセットは 0.5 ms 程度で、1 s 以上になるのはジャンプのときだけ: ベースラインと直近 4 回の起動で確認。codex-06 指摘）

**フェーズ2の測定区間と再測定**（codex-16 指摘4）:

- 測定区間は「フェーズ1を合格した起動」の `journalctl -b` 全体とする。6 時間は再起動からではなく、最初と最後の標本の差（`--min-span 21600`）で数える
- 測定を終えたら、再起動の前に、同じブートで C1・C2 の集計と C3 の確認（(a) の終了時の確認と (b) の Tab4）をすべて行い、下記「判定の優先順位」で結果を決める。再起動してやり直すのは、優先順位の 3 に当たった場合だけ（codex-19 指摘）
- 優先順位の 3 に当たったとき（C1 違反なし、C3 の不合格の条件なし、C1・C2 の判定可能性が `不可`）: そのブートのログを `after_phc2sys_<連番>.log` として残し（上書きしない）、原因を実験ログに記録してから、**再起動して新しいブートで**フェーズ2をやり直す（同じブートでは、途中の欠落や再始動がログに残り続け、何時間足しても `不可` のままになるため）。再起動後は、フェーズ1の P1-1・P1-3〜P1-9 をすべて満たすことを確かめてから測定を始める（カーネルや読み込まれたドライバが変わっていないことを P1-1 で確かめる。codex-17 指摘）。満たさなければ測定せず、フェーズ1の不合格として扱う。
  やり直したときの測定区間も、その（フェーズ1の全項目を満たした）ブートの `journalctl -b` 全体とする
- `C1 違反を観測:` が `あり` なら、判定可能性によらずその時点で不合格とし、やり直さない。観測したログと行を実験ログに残す
- 判定の優先順位（codex-18 指摘。上から順に当てはめ、最初に当てはまったもので決める）:
  1. `C1 違反を観測:` が `あり` → 不合格（やり直さない）
  2. C3 の不合格の条件（(a) のサービスの停止・再始動、MASTER 以外への遷移、終了時の `NRestarts`・`active`・`portState` のいずれかを満たさない、(b) のカメラの不足や状態の不一致）を 1 つでも観測した → 不合格（やり直さない。停止の原因が人の操作であっても、事前の基準に無い例外は設けない）
  3. C1・C2 の判定可能性が `不可` → 上記の手順で再起動してやり直す
  4. それ以外 → C1・C2・C3 を判定し、すべて満たせば合格、1 つでも満たさなければ不合格
- 不合格の場合は、investigation.md に**イテレーション3**として追記する（イテレーション1 §1.5 の「イテレーション2 として追記する」は、イテレーション2 の確認では読み替える）

**C3（イテレーション2 で置き換え。codex-16 指摘5）**: イテレーション1 の C3 は、ptp4l-gm の停止（停止時にポートの状態遷移行は出ない）と、Tab4 で設定を取得できなかったカメラを見逃すため、次に置き換える:

- 事前（フェーズ2の直前予測と同時）: 試験に使うカメラの台数とシリアル番号を実験ログに記録する（Tab1 Channel Manager に登録してあるもの）
- (a) GM の継続: 測定区間の `journalctl -b -u ptp4l-gm --no-pager -o short-iso` で、最初の `Started ptp4l-gm.service` の後に `Stopping` / `Stopped` / `Started` の行が無く、ptp4l のプロセス ID が 1 つ。`port 1 (enp7s0): assuming the grand master role` が 1 回以上あり、その後に enp7s0 が MASTER 以外の状態（LISTENING / UNCALIBRATED / SLAVE / FAULTY）へ遷移していない。測定終了時に `systemctl show -p NRestarts ptp4l-gm` が `NRestarts=0`、`systemctl is-active ptp4l-gm` が `active`。
  さらに終了時の PTP ポートの状態を `sudo pmc -u -b 0 -f /etc/ptp4l-gm.conf 'GET PORT_DATA_SET'` で確かめ、応答の `portState` が `MASTER` であること（ptp4l-gm のポートは enp7s0 の 1 つだけ。codex-17 指摘）。
  応答が得られない（エラー、または 10 秒以内に `PORT_DATA_SET` の応答が出ない）場合は、MASTER を確認できないので C3 を不合格とする。
  pmc は ptp4l の UNIX ソケット `/var/run/ptp4l`（root のみ書き込み可）を使うため root が要る（2026-12-08 に root なしでは `uds: bind failed: Permission denied` になることを確認。root での応答の形式は未照合）
  （2026-12-08 に、停止・起動時は `-u ptp4l-gm` の出力に systemd の `Stopping` / `Stopped` / `Started` の行が出ることを確認）
- (b) カメラ: 測定終了時に Tab4 の PTP 整合性チェックを実行し、事前に記録した**全台**のシリアル番号が表にあり、それぞれ「PTP」列が有効、「PTP Status」列が `Slave`。表に無い（設定を取得できなかった）カメラが 1 台でもあれば不合格

**実験ログ**: `experiments/fix-verification/experiment_log.md` の「フェーズ1（イテレーション2）」に、適用の直前に予測（P1-3〜P1-7 の時刻、P1-2 の初回 probe の有無）を記録してから手順 1 を実行し、実測と照合を記録する。
