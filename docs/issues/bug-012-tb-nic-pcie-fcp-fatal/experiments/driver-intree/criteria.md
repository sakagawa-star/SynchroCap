# 実験 criteria: NIC のドライバをもとの版（in-tree の atlantic）に戻すと、致命的エラーは起きなくなるか

- 案件: bug-012
- 作成日: 2026-12-24。Codex レビュー収束（codex-26）、2026-12-24 ユーザー承認（criteria lock）
- 発案: ユーザー（2026-12-24）。「NIC のドライバの変更（戻す）を最初にやる。この時は Gen3 で。PCIe がフリーズする原因を突き止める。一番怪しいのが NIC のドライバ」
- 位置づけ: `../../investigation.md`「切り分けの計画」の段 (2)。カーネル 6.17 の実験（`../kernel-6/`）とアダプタ A の Gen2 の実験（`../gen2-long-run-a/`）より先に行う
- 関連:
  - `../gen2-long-run/criteria.md`（手順・無効の条件・中止の条件の元。以下「B の criteria」）、同 `run_once.sh`
  - `../link-speed/criteria.md`（RX・IRQ の設定。比べる相手の BadDLLP の件数。以下「link-speed criteria」）
  - `../kernel-6/check_ready.sh`（開始前の確認）
  - `../../README.md`、`../../investigation.md`
- 本文書は CLAUDE.md「実験・検証の進め方（予測→実行→照合）」に従う。Codex レビューで重要度「高・中」がゼロになり、ユーザーが承認してから実験に着手する（criteria lock）

## 1. 答える問い

これまでの致命的エラー 4 回は、すべて bug-010 の修正版 atlantic・カーネル 7.0.0-44・Gen3 で起きた。カーネルは 7.0.0-44 のまま、atlantic だけをもとの版に戻し、カメラ 8 台を 1920 × 1200・BayerGR8・30 fps、アダプタ B、Gen3（8.0 GT/s x2）で同時に取り込むとき:

- **Q1**: 致命的エラー（定義は B の criteria 1 章）は起きなくなるか。2 つの段階で調べる
  - **段階 1**: もとの版で合計 8 時間
  - **段階 2**: 段階 1 が「起きない」のときだけ、修正版に戻して合計 8 時間まで（同じ条件で再び起きるかを確かめる）
- **Q2**: `06:01.0` の BadDLLP の件数は、修正版のときと比べて減るか

### もとの版と修正版の違い（2026-12-24 に確認）

| 違い | 内容 |
|---|---|
| ソース | PHC の周波数補正の計算 `hw_atl_b0_mac_adj_param_calc()` の 7 行 |
| ビルドの条件 | もとの版は、1 か所からだけ呼ばれる関数を呼び出し元にまとめない設定でビルドされている。修正版はまとめている。このため、受信処理（`aq_ring_rx_clean`）や初期化など多くの関数で、機械語の構成が違う |

確かめ方: 修正版のソースから 7 行を外し、`-fno-inline-functions-called-once` を付けてビルドすると、関数の一覧と大きさがもとの版とすべて一致した（付けないと 136 行の差）。中身の 1 命令ごとの一致までは確かめていない。srcversion は、もとの版（`DF62284C34E41DB305F07E5`）と一致しなかった（`A64DB01439666B460861F4C`。理由は未確認）。

### 答えの使い方

| 段階 1 | 段階 2 | 言えること | 次の案（ユーザーと決める） |
|---|---|---|---|
| 起きた | 行わない | 修正版であること（7 行とビルドの違い）は、致命的エラーの必要条件ではない。修正版をやめても防げない。両方の版に共通する atlantic の処理が関わる可能性は残る。起きる割合が変わったかは未判定 | カーネル 6.17 の実験（atlantic も 6.17 のものになる） |
| 起きない | 起きた | 修正版が関わることを**支持する**（証明ではない。下の「限界」） | 7 行とビルドの条件のどちらかを分ける実験。修正版を同じビルドの条件で作り直す対策 |
| 起きない | 起きない | この条件では差を見分けられない。修正版が関わるとも関わらないとも言えない | ユーザーと相談する（時間、アダプタ A、50 fps など） |
| 判定なし、または段階 2 が判定なし | — | — | ユーザーと相談する |

Q2 の答えを Q1 の代わりにしない（BadDLLP と致命的エラーの因果は確かめられていない）。

### 限界

- 起き方がドライバによらないのに 8 時間で 0 回になる確率は、Gen3 の全体の割合（約 9.9 時間に 4 回、約 0.41 回/時）で約 4 %、95 % の幅の下側（約 0.11 回/時）で約 41 %
- アダプタ B だけの Gen3 は約 4.04 時間に 1 回（約 0.25 回/時）で、この割合なら約 14 %。B は A より起きにくい可能性があり、そのぶん「起きない・起きない」で終わる可能性も高い
- 段階 1 と 2 は、日と PC の起動が違う

## 2. 固定する条件

link-speed criteria 2 章と同じ（アダプタ B、RX 4096、IRQ `0-7`、露光 10000 µs 固定、カーネル 7.0.0-44、L2SW、chrony の構成）。ただし次のとおり:

| 項目 | 段階 1 | 段階 2 |
|---|---|---|
| atlantic | もとの版 `kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst`、srcversion `DF62284C34E41DB305F07E5` | 修正版 `updates/dkms/atlantic.ko.zst`、srcversion `1F0782E00FFA52111CF4E39` |
| リンク | Gen3（8.0 GT/s x2）。起動した後の値のまま、切り替えない | 同じ |

1 つの段階を始めてから終えるまで、PC を再起動しない。段階の切り替えと実験の後の復元では、3.1・3.3 のとおり再起動する。SSD のファームウェア、BIOS、OS のパッケージは更新しない。

**段階 1 で起きる既知の不具合**: もとの版では PHC が約 4.29 秒飛んで戻る現象（bug-010）が起きる。取り込みはカメラの自走と PC の単調時計で時間を測るので、件数と判定には影響しない。カメラが Slave にならないときは、確認をもう一度だけ行い、それでもならなければ止めて報告する。**段階 1 の間、SynchroCap の録画は行わない。** ログインのときに `check_atlantic.sh` が「修正版が読み込まれていない」と通知するが、想定どおりである。

## 3. 準備

sudo が付くものと再起動はユーザーが行う。

### 3.0 結果のフォルダと、切り替える前の記録（最初に 1 度）

```
mkdir -p docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/driver-intree/results
for p in 00:07.0 06:01.0 07:00.0; do sudo lspci -vvv -s $p; done > docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/driver-intree/results/before-lspci.txt
```

`before-lspci.txt` に 3 か所分の `DevCtl:` があることを確かめる。これは修正版・Gen2 での値で、2026-12-22 の致命的エラー（DLP）と BadDLLP が記録されたのと同じ起動の状態である。3.2 の 2 で比べる相手にする。

### 3.1 もとの版に切り替える（段階 1 の前）

DKMS の修正版は消さず、読み込む版の優先順だけを変える。atlantic は initramfs に入っていない（bug-010 のフックで外してある。2026-12-24 に `lsinitramfs` で確認）ので、initramfs の作り直しは要らない。

```
echo 'override atlantic 7.0.0-44-generic kernel/drivers/net/ethernet/aquantia/atlantic' | sudo tee /etc/depmod.d/zz-atlantic-intree.conf
sudo depmod -a 7.0.0-44-generic
modinfo -n atlantic
```

最後の表示が `/lib/modules/7.0.0-44-generic/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst` であることを確かめてから、PC を再起動する。違えば再起動せずに報告する。書き込みをしない `depmod -n` で、この設定によりもとの版が選ばれることは確認済み（2026-12-24）。

### 3.2 起動した後（両方の段階）

1. `uname -r` が `7.0.0-44-generic`、`cat /sys/module/atlantic/srcversion` が 2 章の値であることを確かめる
2. 3.0 と同じ 3 か所の `lspci` を、保存先を `results/it-lspci.txt`（段階 1）または `results/pt-lspci.txt`（段階 2）に替えて保存し、エラーが報告される状態であることを確かめる。次をすべて満たさなければ、取り込みを始めずに報告する（エラーが起きても数えられず、0 件と取り違えるため）:
   - `06:01.0` の `DevCtl` の `CorrErr`・`NonFatalErr`・`FatalErr` が 3 つとも `+`
   - `06:01.0` の `CEMsk` の `RxErr`・`BadTLP`・`BadDLLP` と、`UEMsk` の `DLP`・`FCP` が、すべて `-`（マスクなし）
   - `00:07.0`（ルートポート）の `RootCmd` の `CERptEn`・`NFERptEn`・`FERptEn` が 3 つとも `+`、`RootCtl` が `before-lspci.txt` と同じ

   `07:00.0`（NIC）の `DevCtl`・`CEMsk`・`UEMsk` は記録し、開始の条件にはしない。正常に動いているときの値の記録がなく（これまでの記録はすべて、NIC が止まって初期化された後の値で、`DevCtl` は 3 つとも `-`）、致命的エラー 4 回はすべて `06:01.0` が検出しているため。`07:00.0` の `NonFatalErr`・`FatalErr` のどちらかが `-` の段階では、NIC が自分で検出したエラーはカーネルログに出ないことがある。これは 5 章の「致命的エラーの記録がない停止」で補い、結果にこの制約を書く
3. link-speed criteria 4.1 の 2 のコマンドで RX を 4096、IRQ を `0-7` にする
4. 開始前の確認を行い、すべて合格することを確かめる:

   ```
   bash docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/check_ready.sh 8.0 '<PC の起動時刻>' '<3 の設定の後、リンクが上がってから 10 秒以上たった時刻>'
   ```

   2 回目からは、前の回の開始時刻だけを渡す

### 3.3 修正版に戻す（段階 2 の前。段階 2 を行わないときも、実験が終わったら必ず行う）

```
sudo rm /etc/depmod.d/zz-atlantic-intree.conf
sudo depmod -a 7.0.0-44-generic
modinfo -n atlantic
```

表示が `/lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko.zst` であることを確かめてから再起動し、srcversion が `1F0782E00FFA52111CF4E39` であることを確かめる。

### 3.4 切り替えた後に 7.0.0-44 で正常に起動できないとき

1. PC の電源を入れ直し、GRUB のメニュー（5 秒間）で「Ubuntu の詳細オプション」（英語表示なら Advanced options for Ubuntu）→ `6.17.0-35-generic`（recovery mode ではないほう）を選ぶ。`override` は 7.0.0-44-generic だけが対象なので、6.17 には影響しない
2. 7.0.0-44 の優先順を修正版に戻す。今動いているカーネルではなく 7.0.0-44 を対象にするため、`modinfo` に `-k` を付ける:

   ```
   sudo rm /etc/depmod.d/zz-atlantic-intree.conf
   sudo depmod -a 7.0.0-44-generic
   modinfo -k 7.0.0-44-generic -n atlantic
   ```

3. 表示が `/lib/modules/7.0.0-44-generic/updates/dkms/atlantic.ko.zst` であることを確かめ、再起動する（既定で 7.0.0-44 が起動する）。`uname -r` と srcversion `1F0782E00FFA52111CF4E39` を確かめる

`tools/dkms/atlantic-ptpfix/README.md` の「元に戻す」は修正版を削除する手順なので、本実験の復元には使わない。

## 4. 手順

1 回 3600 秒の取り込みを、段階ごとに、有効な回の合計が 28800 秒（8 時間）になるまで、または致命的エラーが 1 回起きるまで繰り返す。日をまたいでもよい。1 回の手順:

1. 直前予測を、本文書と同じフォルダの `experiment_log.md` に書く（B の criteria 6 章の表の項目）
2. srcversion が 2 章の値であることと、3.2 の 4 の確認の合格を確かめる
3. 取り込む（段階 1 の識別子は `it-B-30fps`、段階 2 は `pt-B-30fps`）:

   ```
   bash docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/gen2-long-run/run_once.sh <識別子> 3600 docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/driver-intree/results
   ```

4. 有効か無効かを判定し、予測と照合して `experiment_log.md` に記録する

無効の条件・中止の条件は B の criteria 4.3・4.4 と同じ。ただし (i) の値は 8.0 GT/s x2 とする。

致命的エラーで終わった回では、カメラに 30 fps の設定が残る。復旧の後、ユーザーの承認を得て、`../kernel-6/criteria.md` 4.4 の `restore_cams.py` の手順で、その回の JSON から実験用の設定に戻す。

## 5. 判定基準

### Q1（段階ごと）

- **起きた**: 「致命的エラーが起きた回」が 1 回以上（「条件外での発生」は含めない）
- **起きない**: 有効な回の取り込み時間の合計が 28800 秒以上で、致命的エラーが 0 回
- **判定なし**: どちらにもならずに終えた場合

**致命的エラーの記録がない停止**: カーネルログに致命的エラーがないのに、取り込みの途中で NIC の受信が止まり（InPackets が増えない、8 台ともフレームが来ない）、そのまま戻らないときは、実験を止め、3.0 と同じ 3 か所の `lspci` とログを保存してユーザーと相談する。この回は、無効として測り直さず、合計の時間にも「起きた」にも入れない。その段階は、相談で扱いが決まるまで「起きない」としない。

2 つの段階の結果から、1 章「答えの使い方」の表で読む。

### Q2

比べる相手は、修正版・B・30 fps・Gen3 の BadDLLP の換算件数（600 秒あたり）53,252 と 61,971（link-speed の 1・3 回目）。段階 1 の有効な回の換算件数が:

- **減った**: すべての回で 17,750 以下（53,252 の 3 分の 1）
- **増えた**: すべての回で 185,913 以上（61,971 の 3 倍）
- **差があるとは言えない**: それ以外

有効な回が 1 回もなければ「判定なし」。0 件の回があれば、終わった後に `sudo lspci -vvv -s 06:01.0` で報告の設定が 3.2 の 2 のとおりで、`CESta` の `BadDLLP` が `-` であることを確かめる。確かめられなければ「判定なし」。致命的エラーが起きた回と段階 2 の件数は、記録だけする。

判定に使わず記録するものは B の criteria 5 章と同じ。ほかに phc2sys の `clock jumped` の回数を記録する。

## 6. 本文書で置いた条件（レビューとユーザーの承認の対象）

1. リンクを Gen3 で行うこと（NIC が止まる可能性がある条件をあえて使う）
2. もとの版は、カーネル 7.0.0-44 に付いてくる版とすること（6.17 の版ではない）
3. 段階 1 が「起きない」なら、修正版に戻して再び起きるかを確かめること（最大で 8 時間増える）
4. アダプタ B・30 fps のまま行うこと。A のほうが止まった回数は多いが、BadDLLP を比べる相手が B・30 fps の記録であり、カーネル 6.17 の実験とも条件がそろうため
5. カーネル 6.17 の実験とアダプタ A の実験より先に行うこと。両方の criteria は変えない

`src/`・`tools/`・`tests/` の変更はない（pytest は不要）。

## 7. 実験の後の扱い

結果を `../../investigation.md` に書き、1 章の表をもとに次の進め方をユーザーと決める。
