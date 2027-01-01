# 実験 criteria: カーネル 6.17（in-tree の atlantic）に戻すと、NIC の致命的エラーは起きなくなるか

- 案件: bug-012
- 作成日: 2026-12-23（下書き）。Codex レビュー収束（codex-22）。2026-12-24 のユーザーの決定で `../driver-intree/` の後に延期し、その結果と機内モードの条件（ユーザー承認）を反映して改訂。再レビュー収束（codex-29）、2026-12-24 ユーザー承認（criteria lock）
- 発案: ユーザー（2026-12-23）。「アダプタの変更してのテストの前にカーネルを 6 系にしてテストしよう」。カーネルの PCIe の処理の変化を疑っている
- 位置づけ: `../../investigation.md`「切り分けの計画」の段 (4)（段 (2) の「ドライバを in-tree に戻す」を含む）。段 (2) の `../driver-intree/` は 2026-12-24 に終わった（もとの版でも致命的エラーが起きた）
- 関連:
  - `../gen2-long-run/criteria.md`（手順・無効の条件・中止の条件の元。以下「B の criteria」）、同 `run_once.sh`
  - `../link-speed/criteria.md`・`../link-speed/experiment_log.md`（比べる相手の BadDLLP の件数。以下「link-speed criteria」）
  - `../gen2-long-run-a/criteria.md`（本実験の後に行うアダプタ A の実験）
  - `../../README.md`、`../../investigation.md`
- 本文書は CLAUDE.md「実験・検証の進め方（予測→実行→照合）」に従う。Codex レビューで重要度「高・中」がゼロになり、ユーザーが承認してから実験に着手する（criteria lock）

## 1. 答える問い

これまでの致命的エラー 5 回は、すべてカーネル 7.0.0-44・Gen3 で起きた。atlantic は、4 回が bug-010 の修正版、1 回が 7.0 に付いてくるもとの版（`../driver-intree/`）である。カーネル 6.17.0-35 で起動し、アダプタ B を **Gen3**（8.0 GT/s x2）で使い、カメラ 8 台を 1920 × 1200・BayerGR8・30 fps で同時に取り込むとき:

- **Q1**: 合計 8 時間の取り込みの中で、致命的エラー（定義は B の criteria 1 章）は起きるか
- **Q2**: `06:01.0` の BadDLLP の件数は、7.0.0-44 のときと比べて減るか
- **Q3**: PCIe の設定値（`lspci -vvv`）は、7.0.0-44 のときと違うか（数値の判定をしない記録）

Gen2 ではなく Gen3 で行う理由: 7.0 でも Gen2 では BadDLLP が 0 件で、本実験の計画時（B の 4 時間）まで致命的エラーも起きていない。Gen2 で起きなくても、カーネルの効果とリンク速度の効果を見分けられない。

### 答えの使い方

| Q1 | 言えること | 次の案（ユーザーと決める） |
|---|---|---|
| 起きた | カーネル 7.0 は、致命的エラーが起きるための必要条件ではない（修正版 atlantic が必要条件でないことは `../driver-intree/` で確認済み）。6.17 と、それに付いてくる atlantic に戻しても防げない。起きる割合の変化は未判定 | B の Gen2 の実験の判定が「起きない」なら、アダプタ A の実験（7.0・Gen2）に進む。「起きた」「判定なし」なら、A の実験を行うかを決め直す（A の criteria 1 章「始める条件」） |
| 起きない | カーネル 7.0 本体か、7.0 に付いてくる atlantic（6.17 の版との違い）が関わる可能性を**暫定的に**支持する（下の「限界」）。どちらかは分けられない | 時間を延ばして確かめるか、カーネル本体と atlantic を分ける実験をするか。アダプタ A の実験の前に行うかも含めて決める |
| 判定なし | — | ユーザーと相談する |

Q2 は、BadDLLP が出る量にカーネルとドライバが関わるかの答えとする。BadDLLP と致命的エラーの因果は確かめられていないので、Q2 の答えを Q1 の代わりにしない。Q3 に違いがあれば、どの設定が関わりうるかを調べる材料にする。

### 限界

- 起き方がカーネルによらないのに 8 時間で 0 回になる確率は、Gen3 の全体の割合（約 16.8 時間に 5 回、約 0.30 回/時）で約 9 %。アダプタ B だけの割合（約 11.0 時間に 2 回、約 0.18 回/時）なら約 23 %。どちらも見積もりの幅は広く、実際の確率はもっと高いこともある。「起きない」は弱い支持にとどまる
- 上の割合には、アダプタ・fps・RX・atlantic の版・機内モードの違う回が混ざっている。本実験に最も近い条件（B・30 fps・Gen3・7.0 のもとの版）は、約 6.98 時間に 1 回だけである（機内モードは ON）
- 機内モードは、`../driver-intree/` では ON、link-speed では OFF だった。致命的エラーは ON で 3 回、OFF で 2 回起きている。本実験は OFF で行うので、`../driver-intree/` とはカーネルのほかに機内モードも違う
- カーネルと atlantic（それぞれのカーネルに付いてくる版）が同時に変わる
- L2SW のファームウェアとカメラの台数は 2026-10 の状態に戻さないので、「10 月に起きなかった理由」の答えにはならない

## 2. 固定する条件

link-speed criteria 2 章と同じ。ただし次を変える:

| 項目 | 本実験の値 |
|---|---|
| カーネル | 6.17.0-35-generic |
| atlantic | in-tree（`/lib/modules/6.17.0-35-generic/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic.ko.zst`、srcversion `588DA98FFF49F8E0F9D249A`）。修正版の DKMS は 7.0.0-44 にだけ入っているので、6.17 で起動すれば自動で in-tree になる（2026-12-23 に `dkms status` と `modinfo -k` で確認） |
| リンク | Gen3（8.0 GT/s x2）で固定。起動の後の値のまま、切り替えない |
| 機内モード | **OFF**（ユーザー承認、2026-12-24）。確かめ方は、Wi-Fi の rfkill（`/sys/class/rfkill/rfkill*` のうち `type` が `wlan` のもの）の `soft`・`hard` がどちらも 0 であること。Wi-Fi には接続しない（`wlp129s0` の `operstate` が `up` でない）。NetworkManager の Wi-Fi の設定は、保存されている「オフ」のまま変えない |
| 電源モード | **バランス**（`powerprofilesctl get` が `balanced`、`/sys/firmware/acpi/platform_profile` も `balanced`）。2026-12-24 の状態のまま変えない。7.0 の実験の間もこの値だったと考えられるが、各回の値は記録していない。PC は AC 電源につなぐ |

PC は、6.17 で起動してから本実験が終わるまで再起動しない。機内モードは、NetworkManager に保存された「Wi-Fi オフ」が起動のときに適用されて ON に戻ることがあるので、起動の後に必ず確かめる。SSD のファームウェア、BIOS、OS のパッケージは更新しない。

**6.17 で起きる既知の不具合**: in-tree の atlantic では PHC が約 4.29 秒飛んで戻る現象（bug-010）が起きる。取り込みは、カメラの自走（フリーラン）と PC の単調時計で時間を測るので、件数と判定には影響しない。開始前の確認でカメラが Slave にならないときは、`ptp_wait.py` をもう一度だけ行い、それでもならなければ止めて報告する。**本実験の間、SynchroCap の録画は行わない**（同時開始の前提が崩れるため）。

## 3. 準備

始める条件: B の Gen2 の実験（`../gen2-long-run/`）が終わっていること（結果は問わない。致命的エラーで終わった場合は、復旧してから始める）。

sudo が付くものと再起動はユーザーが行う。

1. 7.0 の状態の記録（Q3 と 4 で比べる相手）は、2026-12-24 に取った次の 2 つを使う。新しく取る必要はない:
   - `../driver-intree/results/it-lspci.txt`: `00:07.0`・`06:01.0`・`07:00.0`。7.0.0-44・もとの版の atlantic・Gen3、致命的エラーが起きる前の正常な状態
   - `results/k7-lspci-0500.txt`: `05:00.0`。同じ起動の、FCP が起きて NIC が止まった後（リンクのリセットの対象は `06:01.0` の下なので、`05:00.0` の設定は変わっていない見込み。違いが出たら、その制約を添えて記録する）

   Q3 では、この 2 つを「7.0 の記録」と呼ぶ
2. PC を 6.17.0-35-generic で起動する。次のどちらか:
   - PC の前にいるとき: GRUB のメニュー（5 秒間）で「Ubuntu の詳細オプション」（英語表示なら Advanced options for Ubuntu）→ `6.17.0-35-generic`（recovery mode ではないほう）を選ぶ
   - 離れているとき: `grub-reboot` で次の 1 回だけ 6.17 を指定してから再起動する（2026-12-24 に指定済み。`next_entry` は 1 回の起動で消え、その次の起動は 7.0.0-44 に戻る）:

   ```
   U=$(findmnt -no UUID /)
   sudo grub-reboot "gnulinux-advanced-$U>gnulinux-6.17.0-35-generic-advanced-$U"
   sudo grub-editenv /boot/grub/grubenv list
   sudo reboot
   ```

   GRUB の設定ファイルは変えない。7.0.0-44 で起動したときは、もう一度行う
3. `uname -r` が `6.17.0-35-generic`、`cat /sys/module/atlantic/srcversion` が `588DA98FFF49F8E0F9D249A` であることを確かめる
4. 6.17 の状態を記録する:

   ```
   bash docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/adapter-swap/record_adapter.sh > docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/results/k6-adapter.txt
   for p in 00:07.0 05:00.0 06:01.0 07:00.0; do sudo lspci -vvv -s $p; done > docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/results/k6-lspci.txt
   ```

   `k6-adapter.txt` で、adapter-swap criteria 3.3 の合格条件（uuid は B の `c2010000-0082-8098-a06a-55c3c4f23806`、srcversion は 3 の値に読み替える。`06:01.0`・`07:00.0` は 8.0 GT/s x2）を確かめる
   続けて、エラーが 7.0 と同じように報告される状態かを、7.0 の記録と `k6-lspci.txt` で確かめる。次をすべて満たすこと:
   - `06:01.0`・`07:00.0` の `DevCtl` の `CorrErr`・`NonFatalErr`・`FatalErr` が、7.0 と同じ。`06:01.0` は 3 つとも `+`
   - `06:01.0` の `CEMsk` の `RxErr`・`BadTLP`・`BadDLLP` と、`UEMsk` の `DLP`・`FCP` が、すべて `-`（マスクなし）
   - `00:07.0`（ルートポート）の `RootCtl`（`ErrCorrectable`・`ErrNon-Fatal`・`ErrFatal`）と `RootCmd`（`CERptEn`・`NFERptEn`・`FERptEn`）が、7.0 と同じ

   満たさなければ、取り込みを始めずにユーザーに報告する（エラーが起きても数えられず、0 件と取り違えるため）
5. RX を 4096、IRQ を `0-7` にする（link-speed criteria 4.1 の 2 のコマンド）
6. 機内モードを OFF にする。画面右上のメニューで状態を見て、ON なら OFF にする（離れているときは `sudo rfkill unblock wifi`）。Wi-Fi はオンにしない
7. カメラの設定を戻す。`../driver-intree/` の 7 回目が致命的エラーで終わり、カメラに 30 fps が残っている。8 台の Slave を確かめ、ユーザーの承認を得てから、4.4 の手順で `../driver-intree/results/it-B-30fps-try7.json` の値（50 fps・露光 10000 µs 固定）に戻す
8. 開始前の確認を行う。機内モードと電源モードの状態もここで確かめる。すべて合格することを確かめる:

   ```
   bash docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/check_ready.sh 8.0 '<PC の起動時刻>' '<5 の設定の後、リンクが上がってから 10 秒以上たった時刻>'
   ```

   訂正できないエラーは PC の起動から、リンクの変化は 5 の設定が済んでから調べる（起動と RX の設定では、正常でもリンクの変化が記録されるため）。2 回目からは、前の回の開始時刻だけを渡し、両方をその時刻から調べる

6.17 で起動できない、画面が出ない、合格しない項目がある場合は、取り込みを始めない。起動できないときは電源を切って入れ直せば、既定の 7.0.0-44 で起動する。

## 4. 手順

### 4.1 回数

1 回 3600 秒の取り込みを、有効な回の取り込み時間の合計が 28800 秒（8 時間）になるまで、または致命的エラーが 1 回起きるまで繰り返す。日をまたいでもよい。

### 4.2 1 回の手順

1. 直前予測を、本文書と同じフォルダの `experiment_log.md` に書く（B の criteria 6 章の表の項目）
2. 3 章の 8 の確認を行う（時刻は、前の回の開始時刻）
3. 取り込む:

   ```
   bash docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/gen2-long-run/run_once.sh k6-B-30fps 3600 docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/results
   ```

   （スクリプトはリンク速度を決め打ちしていないので、Gen3 でもそのまま使える）

4. 機内モード・Wi-Fi・電源モードが、取り込みの間に 2 章のとおりだったことを確かめる。NetworkManager の記録から、機内モードの変化と Wi-Fi への接続の動きを調べ、終わった後の値も確かめる:

   ```
   bash docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/check_after.sh '<その回の T0>'
   ```

   電源モードの途中の変化は記録に残らないので、前後の値だけで確かめる
5. 有効か無効かを判定し、予測と照合して `experiment_log.md` に記録する

### 4.3 無効の条件・中止の条件

B の criteria 4.3・4.4 と同じ。ただし (i) の値は 8.0 GT/s x2 とする。加えて、4.2 の 4 の `check_after.sh` が不合格の回（機内モードが ON になった、Wi-Fi に接続した、電源モードが違う、これらの値や記録を読めない）は無効とする（その後に致命的エラーが起きた場合は、B の criteria 4.3 の「条件外での発生」とする）。

### 4.4 終わった後

**カメラの設定**: 実験の間のカメラの設定（50 fps・露光 10000 µs 固定）は、正常に終わった回ではスクリプトが戻す。致命的エラーで終わった回では戻せず、カメラに 30 fps が残る。このときは、下の再起動でリンクが戻り、RX・IRQ の設定と 8 台の Slave を確かめた後に、ユーザーの承認を得て、その回の JSON で戻す:

```
micromamba run -n SynchroCap python docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/restore_cams.py docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/kernel-6/results/<その回>.json --dry
```

で今の値を読み、`--dry` を外して書き込む。8 台すべてで `FAILED` がなく、`read` が `orig` と同じになれば完了とする。アダプタ A に交換する場合は、交換して起動した後、A の最初の取り込みの前に行う。本来の設定（15 fps・自動露光）に戻すのは、`../gen2-long-run-a/criteria.md` 8 章のとおり別に決める。

**カーネル**: 致命的エラーで終えた場合は、先に B の criteria 4.4 の記録を取る。ユーザーが PC を再起動すると、既定の 7.0.0-44（修正版 atlantic）に戻る。`uname -r` が `7.0.0-44-generic`、`/sys/module/atlantic/srcversion` が `1F0782E00FFA52111CF4E39` であることを確かめる。アダプタ A に交換する場合は、この再起動を `../gen2-long-run-a/criteria.md` 3 章の電源断と起動で兼ねてよい。その場合も、同章の 1（B の記録）は省かず、電源を切る前に行う。

## 5. 判定基準

### Q1

- **起きた**: 「致命的エラーが起きた回」が 1 回以上（「条件外での発生」は含めない）
- **起きない**: 有効な回の取り込み時間の合計が 28800 秒以上で、致命的エラーが 0 回
- **判定なし**: どちらにもならずに終えた場合

### Q2

比べる相手は、7.0・B・30 fps・Gen3・機内モード OFF の BadDLLP の換算件数（600 秒あたり）53,252 と 61,971（link-speed の 1・3 回目。atlantic は修正版）。`../driver-intree/` の有効な 6 回（もとの版・機内モード ON、44,191〜66,150）は、判定に使わず参考として並べて書く。本実験の有効な回の換算件数（`count_errors.py` の出力）が:

- **減った**: すべての回で 17,750 以下（53,252 の 3 分の 1）
- **増えた**: すべての回で 185,913 以上（61,971 の 3 倍）
- **差があるとは言えない**: それ以外

3 倍は link-speed criteria 3 章の判定線と同じ。有効な回が 1 回もなければ「判定なし」。BadDLLP の換算件数が 0 件の回があった場合は、取り込みが終わった後にユーザーに `sudo lspci -vvv -s 06:01.0` を取ってもらい、報告の設定が 3 章の 4 のとおりで、`CESta` の `BadDLLP` が `-`（報告されずに残ったエラーがない）ことを確かめる。確かめられなければ Q2 は「判定なし」とする。致命的エラーが起きた回の件数は、Q2 の判定に使わず記録だけする。

### Q3

7.0 の記録と `k6-lspci.txt` の差を `experiment_log.md` に書き出す。リンク速度、エラーの記録（UESta・CESta・HeaderLog）、割り込みの番号・アドレスの差は除く。

判定に使わず記録するものは B の criteria 5 章と同じ。ほかに、phc2sys の `clock jumped` の回数を記録する。

## 6. 本文書で置いた条件（レビューとユーザーの承認の対象）

1. リンクを Gen3 で行うこと（NIC が止まる可能性がある条件をあえて使う）
2. アダプタ B のまま行うこと
3. 30 fps・合計 8 時間・致命的エラー 1 回で終えること
4. カーネルとドライバを同時に戻すこと
5. 機内モードを OFF に固定すること（2026-12-24 ユーザー承認）と、電源モードをバランスに固定すること
6. アダプタ A の実験（7.0・Gen2）より先に行うこと。A の実験の criteria は変えず、その「始める条件」（B の Gen2 の判定が「起きない」）もそのまま使う。本実験の Q1 が「起きない」なら、A の実験の前に進め方をユーザーと決め直す

`src/`・`tools/`・`tests/` の変更はない（pytest は不要）。

## 7. 実験の後の扱い

結果を `../../investigation.md` に書き、1 章の表をもとに次の進め方をユーザーと決める。
