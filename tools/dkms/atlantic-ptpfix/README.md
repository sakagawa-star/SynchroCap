# atlantic-ptpfix

## 目的

Aquantia AQC107 用のカーネルドライバ atlantic には、PTP の周波数調整で負の値を u32 に入れてしまい、PHC（NIC の時計）が約 4.29 秒（2^32 ns）飛ぶ不具合がある。
本ディレクトリは、`hw_atl_b0_mac_adj_param_calc()` で負の値を 0 に切り詰めるパッチを、実行中のカーネルと同じ Ubuntu タグのソースに当て、DKMS でビルドして in-tree の atlantic を置き換えるためのものである。
詳細は `docs/issues/bug-010-atlantic-phc-time-jump/` を参照。

## 対象

StarTech TB310G2（AQC107、FW 3.1.121）、カーネル 7.0.0-44-generic。

## ソースの準備

root 不要。

```bash
tools/dkms/atlantic-ptpfix/fetch_source.sh /tmp/atlantic-ptpfix-7.0.0-44.44
```

## インストール

**対象は開発機 aurora2 だけ**（ルートディスク・PCI アドレス・復旧用カーネルを aurora2 の値で固定している）。他の PC では実行しない。

リポジトリのルート（`~/git/SynchroCap`）で、通常のターミナルから実行する。先に「ソースの準備」を済ませておく。

**段階 0: 前提の確認**: `sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh precheck` が `OK: 再起動してよい` ではなく `OK: 前提を満たす`（終了コード 0）を出すことを確かめる。NG なら以降を実行しない

**段階 1: DKMS への登録**（1 行ずつ実行する。エラーが出たら、「元に戻す」の段階 1 を実行して `DKMS CLEAN` が出ることを確かめ、原因を直してからこの段階 1 の先頭から実行し直す）

```bash
sudo cp -r /tmp/atlantic-ptpfix-7.0.0-44.44 /usr/src/atlantic-ptpfix-7.0.0-44.44
sudo dkms add -m atlantic-ptpfix -v 7.0.0-44.44
sudo dkms build -m atlantic-ptpfix -v 7.0.0-44.44
sudo dkms install -m atlantic-ptpfix -v 7.0.0-44.44
```

**段階 2: initramfs とカーネルの固定**（`ALL OK` が出なければ、原因を直して段階 2 の先頭から実行し直す）

```bash
sudo install -m 0755 tools/dkms/atlantic-ptpfix/initramfs-hook /etc/initramfs-tools/hooks/atlantic-ptpfix \
  && sudo update-initramfs -u -k 7.0.0-44-generic \
  && sudo apt-mark hold linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04 \
       linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic \
       linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44 \
       linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic \
  && mkdir -p ~/.config/autostart \
  && sed "s#@REPO@#$(git rev-parse --show-toplevel)#" tools/dkms/atlantic-ptpfix/atlantic-ptpfix-check.desktop \
       > ~/.config/autostart/atlantic-ptpfix-check.desktop \
  && sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh applied \
  && echo "ALL OK"
```

**段階 3**: `ALL OK` が出たときだけ `sudo reboot` する。出なかったときは再起動しない。

`apt-mark hold` の対象の選び方（2026-12-08 時点の `dpkg -l` で確認した、7.0.0-44 に属するパッケージとメタパッケージ）:

- メタパッケージ 3 つ（`linux-generic-hwe-24.04` ほか）: 新しい版のカーネル（7.0.0-45 など）が入るのを止める
- 版付きのパッケージ（`linux-image-7.0.0-44-generic` ほか）: 同じ版名のまま中身だけ更新されると、in-tree のモジュールとヘッダーが差し替わり、DKMS でビルドした修正版と食い違うおそれがあるため、これも止める
- unattended-upgrades（`/etc/apt/apt.conf.d/20auto-upgrades` で有効）は hold されたパッケージを更新しない

autostart の 2 行（`mkdir` と `sed`）は sudo なしで実行する。`~/.config/autostart` は録画に使うデスクトップのユーザーのもの。

フック（`initramfs-hook`）が要る理由: initramfs-tools はネットワークのドライバを `kernel/drivers/net/ethernet` からディレクトリ単位でコピーするため、`update-initramfs` だけでは in-tree 版の atlantic が initramfs に入り、起動時に先に読み込まれる。フックは 7.0.0-44-generic の initramfs から atlantic を外す。起動後はルートファイルシステムから修正版が読み込まれる。この PC は initramfs の段階でネットワークを使わない（ルートは内蔵 NVMe）。`verify_initramfs.sh applied` は、再起動の前に initramfs と復旧用カーネルの状態を確かめる（何も変更しない）。
再起動で入れ替える理由: 動作中に `rmmod` すると enp7s0 が落ち、ptp4l / phc2sys も止める必要があるため、再起動のほうが確実。

## 確認

再起動後に次を確認する。

- `dkms status` に `atlantic-ptpfix/7.0.0-44.44, 7.0.0-44-generic, x86_64: installed` が出る
- `modinfo -n atlantic` が `/lib/modules/7.0.0-44-generic/updates/dkms/` 配下を指す
- `cat /sys/module/atlantic/srcversion` と `modinfo -F srcversion atlantic` が一致する
- `sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh applied` が `OK: 再起動してよい` を出す（initramfs の一覧と modules.dep を最後まで読めたうえで atlantic が無いこと、他に欠けたファイルが無いこと、復旧用カーネルの状態を含む）
- `apt-mark showhold` に上記 11 パッケージがすべて出る
- `tools/dkms/atlantic-ptpfix/check_atlantic.sh` が終了コード 0 で `OK` を出す

## 起動に問題が出たとき

GRUB のメニュー（起動時に 5 秒表示）で「Advanced options for Ubuntu」から 6.17.0-35-generic を選んで起動し、「元に戻す」を実行する。
フックは 7.0.0-44-generic 以外の initramfs を変えないので、6.17.0-35-generic は修正前と同じ構成で起動する。`verify_initramfs.sh applied` は、再起動の前に 6.17.0-35-generic のメニュー項目と initramfs があることを確かめている。

## 元に戻す

7.0.0-44-generic・6.17.0-35-generic のどちらで起動していても実行できる。

**段階 1: DKMS からの削除**（DKMS がどの途中状態でも同じ結果になる。`DKMS CLEAN` が出なければ、原因を直して段階 1 の先頭から実行し直す）

```bash
if [ -e /var/lib/dkms/atlantic-ptpfix/original_module ]; then
  echo "NG: original_module がある。何も消さずに止める（調べる）"
else
  sudo dkms remove -m atlantic-ptpfix -v 7.0.0-44.44 --all; echo "dkms remove の終了コード: $?（0 でも 3 でもよい）"
  sudo rm -rf /var/lib/dkms/atlantic-ptpfix /usr/src/atlantic-ptpfix-7.0.0-44.44 \
    && sudo rm -f /lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko /lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko.zst \
    && sudo depmod -a 7.0.0-44-generic \
    && echo "DKMS CLEAN"
fi
```

最初に `/var/lib/dkms/atlantic-ptpfix/original_module`（DKMS が元のモジュールを退避した場所）の有無を確かめ、あれば `dkms remove` を含めて何も実行しない（`dkms remove` は退避物を戻した後に消す分岐を持つため、その前に止める）。本 PC では退避は起きないので、止まったら調べる。
退避物が無ければ、`dkms remove` で正常な登録を消す。登録が無い・途中で止まった登録（終了コード 3 など）でも、続く行が残りを消すので、そこで止めなくてよい。
続く行は、DKMS の登録先（`/var/lib/dkms/atlantic-ptpfix` 全体）、ソース、配置済みの修正版を消し、modules.dep を作り直す（in-tree 版が選ばれるようになる）。

**段階 2: initramfs と固定の解除**（`ALL OK` が出なければ、原因を直して段階 2 の先頭から実行し直す）

```bash
sudo rm -f /etc/initramfs-tools/hooks/atlantic-ptpfix \
  && sudo update-initramfs -u -k 7.0.0-44-generic \
  && sudo apt-mark unhold linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04 \
       linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic \
       linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44 \
       linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic \
  && rm -f ~/.config/autostart/atlantic-ptpfix-check.desktop \
  && sudo tools/dkms/atlantic-ptpfix/verify_initramfs.sh removed \
  && echo "ALL OK"
```

**段階 3**: `ALL OK` が出たときだけ `sudo reboot` する。

`update-initramfs -u -k 7.0.0-44-generic` は、7.0.0-44-generic のイメージが壊れていても無くても作り直す。

## カーネルを更新したいとき

カーネルは固定してあり、自動では更新されない。更新する場合は人が決めて行う。
新しいカーネルでは DKMS がビルドしない（`BUILD_EXCLUSIVE_KERNEL`）ため、そのままでは in-tree の atlantic（未修正）に戻る。
先に新しいカーネルに対応するタグでパッチ・定数・`dkms.conf` を作り直す案件を起票し、それが済んでから hold を外して更新する。

## 自己チェックの警告が出たとき

警告の内容（カーネルが変わった／修正版が読み込まれていない／hold が外れている）に従い、「確認」の項目を順に調べる。録画の前に解消する。

## 見分け方

`journalctl -u phc2sys-gm | grep "clock jumped"` に出て、オフセットが 2^32 ns（4294967296）前後なら本不具合。
