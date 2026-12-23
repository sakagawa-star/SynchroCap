# 実験ログ: アダプタを同じ型の別の個体に替えると FCP は起きなくなるか

- 案件: bug-012
- criteria: `criteria.md`（2026-12-22 ユーザー承認、criteria lock）
- 状態を読むスクリプト: `record_adapter.sh`（criteria 3.3 の項目。読み取りのみ、sudo 不要）
- A = 今までのアダプタ（uuid `d0010000-0082-8098-20e4-96c4aab24306`、MAC `e8:ea:6a:94:6a:75`）、B = 予備（uuid `c2010000-0082-8098-a06a-55c3c4f23806`、MAC `e8:ea:6a:94:67:89`）

## 有効な取り込み時間の合計

| 回 | 結果 | 有効な秒数 | 合計 |
|---|---|---|---|
| `swap-B-50fps-try1`（12-22 11:35〜12:35） | 有効、FCP なし | 3600 | 3600 / 25200 |
| `swap-B-50fps-try2`（12-22 12:36〜13:36） | 有効、FCP なし | 3600 | 7200 / 25200 |
| `swap-B-50fps-try3`（12-22 13:37〜14:37） | 有効、FCP なし | 3600 | 10800 / 25200 |
| `swap-B-50fps-try4`（12-22 14:38〜15:20） | **DLP（FCP 以外の致命的エラー）で中止。扱いは相談待ち** | 未定（エラーまで 2539） | 10800 / 25200 |

**1 日の回数の変更（2026-12-22、4 回目の実行中にユーザーが承認）**: 段 (1) criteria の「1 日に 3〜4 回まで」を、この日に限り外し、7 回目まで続けて行う。変更の時点で FCP は 0 件。判定の基準（FCP の有無、有効・無効の条件、合計 25200 秒）は変えない。

## 交換の前の A の記録（2026-12-22 11:25）

全文: `results/adapter-A-before.txt`

| 項目 | A の値 |
|---|---|
| uuid | `d0010000-0082-8098-20e4-96c4aab24306` |
| MAC アドレス | `e8:ea:6a:94:6a:75` |
| アダプタの NVM の版 | 23.0 |
| NIC のファームウェア | 3.1.121 |
| Thunderbolt のリンク | 上り・下りとも 20.0 Gb/s × 2 |
| PCIe のリンク | `00:07.0`・`05:00.0` 2.5 GT/s x4、`06:01.0`・`07:00.0` 8.0 GT/s x2 |
| NIC の名前・IP・MTU | enp7s0、10.10.10.101/24、9126 |
| ドライバ | srcversion `1F0782E00FFA52111CF4E39` |
| RX / TX、IRQ | 2048 / 4096、196〜205 すべて `0-23`（再起動の後の値。取り込みの前に 4096 と `0-7` にする） |

この起動（2026-12-22 10:10:17）で Uncorrectable・FCP はない。

## B への交換（2026-12-22）

ユーザーが PC の電源を切って A を B に差し替えた。PC の起動は 11:31:25。

### B の記録（11:32）と合格条件の確認（criteria 3.3）

全文: `results/adapter-B-before.txt`

| 項目 | A | B | 判定 |
|---|---|---|---|
| uuid | `d0010000-0082-8098-20e4-96c4aab24306` | `c2010000-0082-8098-a06a-55c3c4f23806` | 合格（違う） |
| MAC アドレス | `e8:ea:6a:94:6a:75` | `e8:ea:6a:94:67:89` | 合格（違う） |
| アダプタの NVM の版 | 23.0 | 23.0 | 同じ（記録のみ） |
| NIC のファームウェア | 3.1.121 | 3.1.121 | 同じ（記録のみ） |
| Thunderbolt のリンク | 20.0 Gb/s × 2 | 20.0 Gb/s × 2 | 合格 |
| PCIe のリンク（4 か所） | 2.5 GT/s x4、2.5 GT/s x4、8.0 GT/s x2、8.0 GT/s x2 | 同じ | 合格 |
| NIC の名前・IP・MTU | enp7s0、10.10.10.101/24、9126 | 同じ | 合格 |
| ドライバの srcversion | `1F0782E00FFA52111CF4E39` | 同じ | 合格 |

- B の Thunderbolt の認証は 11:31:32 に済んでいた（status authorized）
- リンク: 11:31:38 `link change old 0 new 10000`。ptp4l-gm: 11:31:46 `LISTENING to MASTER`
- この起動で Uncorrectable・FCP はない
- RX 2048、IRQ 196〜205 は `0-23`（再起動の後の値。取り込みの前に設定する）

## B の取り込みの前の準備（2026-12-22 11:33〜11:35）

段 (1) criteria 3 章の 1〜4。

| 項目 | 値 | 確かめ方 |
|---|---|---|
| 1. RX | 4096（TX 4096） | `ethtool -g enp7s0`。ユーザーが sudo で設定 |
| 2. IRQ 196〜205 の `smp_affinity_list` | すべて `0-7` | `/proc/irq/*/smp_affinity_list`。ユーザーが sudo で設定 |
| 3. リンク | 11:33:42 断、11:33:48 `link change old 0 new 10000` | `journalctl -k`（RX の変更によるもの） |
| 3. ptp4l-gm | 11:33:54 `LISTENING to MASTER` | `journalctl -u ptp4l-gm` |
| 4. カメラ 8 台の PtpStatus | 11:34:57 に 8 台とも Slave | `ptp_wait.py`（`05520125` が最後） |

SynchroCap は動いていない。

## B の 1 回目 `swap-B-50fps-try1`

### 直前予測（2026-12-22 11:35、開始前に記録）

予測の元: A の 50 fps の有効な 1 時間の回（inv-003 の `1-1-2048-try2`・`try3`、`1-2-4096-try3`、`1-3-8184-try3`）。

| 項目 | 予測 |
|---|---|
| FCP | 起きない（A と同じ割合 0.48 回/時なら、1 時間で起きる確率は約 38 %） |
| BadDLLP の件数/5 秒 | 400〜1,500（A の 50 fps の有効な回の平均は 615〜1,444） |
| カメラごとの StreamDeliveredFrameCount − 期待フレーム数（180000） | +285〜+300（A: +290〜+294） |
| InDroppedDma の増分 | 0 |
| 無効になる回の有無 | なし |

### 実行（2026-12-22 11:35:12〜12:35:12）

`results/swap-B-50fps-try1.json`、`-aux.tsv`（61 行）、`-kern.log`、`-stdout.log`。スクリプトは exit code 0。終了時の `Library.init was not called` の例外は段 (1) と同じ（JSON の保存の後）。

### 結果: 有効、FCP なし

| 項目 | 値 | 判定 |
|---|---|---|
| FCP・Uncorrectable、`07:00.0` の Fatal | 0 件 | — |
| `invalid` / `error` / `counters_missing` | すべて空 | 該当なし |
| (a) リンクの断 | 0 件 | 該当なし |
| (c) StreamDeliveredFrameCount の増分 | 180290〜180293（下限 179820） | 該当なし |
| (d) RX | 4096（TX 4096） | 該当なし |
| (g) GevSCPSPacketSize（始まり／終わり） | 8 台とも 9000 / 9000 | 該当なし |
| (f) 設定の戻し | `unrestored` `stop_failed` `errors` 8 台とも空 | 該当なし |

有効な取り込み時間: 3600 秒。合計 3600 / 25200 秒。

判定に使わず記録するもの:

| 項目 | 値 |
|---|---|
| **InDroppedDma** | **12** |
| StreamResendRequestedPackets | `05520125` 3、`05520126` 3、`05520128` 9、`41520557` 3、ほかは 0（計 18） |
| StreamPacketLossFrameCount・StreamLostFrameCount | 8 台とも 0（フレームの欠けはない） |
| InErrors、softnet の dropped、Udp の InErrors・RcvbufErrors | 0 |
| BadDLLP の件数/5 秒（718 区間） | 最小 569、中央値 711、平均 712、最大 996（A の 50 fps は約 600〜1,450） |
| `06:01.0` の BadDLLP の累計 | 0 → 514395 |
| PHY / MAC の温度 | 最高 64.8 ℃ / 63.8 ℃ |
| Thunderbolt・PCIe のリンク | 61 行とも変化なし |
| `07:00.0` の訂正可能エラー | 9 件（Physical Layer 7、Data Link Layer 2） |

### 予測と実測の照合

| 項目 | 予測 | 実測 | 一致 |
|---|---|---|---|
| FCP | 起きない | 起きない | 一致 |
| BadDLLP の件数/5 秒 | 400〜1,500 | 569〜996 | 一致 |
| StreamDeliveredFrameCount − 180000 | +285〜+300 | +290〜+293 | 一致 |
| InDroppedDma の増分 | 0 | 12 | **外れた** |
| 無効になる回の有無 | なし | なし | 一致 |

**InDroppedDma 12 の調査**:

- 事実: `sar -n EDEV` の enp7s0 の rxdrop/s は、12:00:00〜12:10:09 の区間だけ 0.02（約 12 件にあたる）で、ほかの区間は 0。12 件はこの約 10 分間に出た
- 事実: 同じ区間の 12:00:59 に、`snap.firmware-updater.firmware-notifier` が `fwupd.service`（ファームウェアの更新の確認。ハードウェアを調べる）を起動した。12:01:24 と 12:06:18 には `07:00.0` の訂正可能エラー（RxErr）も出たが、同じエラーはほかの区間にも出ている
- 事実: A の 50 fps の有効な 4 回と段 (1) の `s1-30fps-try1` では InDroppedDma・再送とも 0。これらの回の間に `fwupd.service` が起動した記録はない（定期の `fwupd-refresh` だけの起動はあった）
- 推測: `fwupd` の起動でホスト側の受け取りが一時的に遅れ、受信バッファがあふれた可能性がある。1 回の一致だけなので確かめられていない。B の個体の違いによる可能性も残る
- FCP との関係: 3 回の FCP の直前 3 分に `fwupd` の起動はない
- 判定（FCP の有無、有効・無効）には影響しないので、次の回に進む。次の回からは、InDroppedDma の累計を 10 秒ごとに記録して時刻を絞る（読み取りのみ。判定には使わない）
- inv-003 への申し送り: RX 4096 で InDroppedDma が 1 以上になった例。inv-003 の再開のときに扱いを決める（本実験の回は inv-003 の判定には使わない）

## B の 2 回目 `swap-B-50fps-try2`

### 直前予測（開始前に記録）

| 項目 | 予測 |
|---|---|
| FCP | 起きない（A と同じ割合なら 1 時間で約 38 %） |
| BadDLLP の件数/5 秒 | 500〜1,100（1 回目: 569〜996） |
| StreamDeliveredFrameCount − 180000 | +288〜+295 |
| InDroppedDma の増分 | 0（回の間に `fwupd.service` が起動した場合は 1 以上もありうる） |
| 無効になる回の有無 | なし |

### 実行（2026-12-22 12:36:34〜13:36:34）

`results/swap-B-50fps-try2.json`、`-aux.tsv`（61 行）、`-dropped.tsv`（362 行）、`-kern.log`、`-stdout.log`。スクリプトは exit code 0。終了時の `Library.init was not called` の例外は 1 回目と同じ。

### 結果: 有効、FCP なし

| 項目 | 値 | 判定 |
|---|---|---|
| FCP・Uncorrectable、`07:00.0` の Fatal | 0 件 | — |
| `invalid` / `error` / `counters_missing` | すべて空 | 該当なし |
| (a) リンクの断 | 0 件（carrier_changes の増分 0） | 該当なし |
| (c) StreamDeliveredFrameCount の増分 | 180290〜180293（下限 179820） | 該当なし |
| (d) RX | 4096（TX 4096） | 該当なし |
| (g) GevSCPSPacketSize（始まり／終わり） | 8 台とも 9000 / 9000 | 該当なし |
| (f) 設定の戻し | `unrestored` `stop_failed` `errors` 8 台とも空 | 該当なし |

有効な取り込み時間: 3600 秒。合計 7200 / 25200 秒。

判定に使わず記録するもの:

| 項目 | 値 |
|---|---|
| InDroppedDma | 増分 0（累計は 12 のまま。10 秒ごとの 362 行とも 12） |
| StreamResendRequestedPackets・StreamPacketLossFrameCount・StreamLostFrameCount | 8 台とも 0 |
| InErrors、softnet の dropped、Udp の InErrors・RcvbufErrors | 0 |
| BadDLLP の件数/5 秒（720 区間） | 最小 629、中央値 745.5、平均 746、最大 988 |
| `06:01.0` の BadDLLP の累計 | 514395 → 1053653 |
| PHY / MAC の温度 | 最高 65.6 ℃ / 64.5 ℃ |
| Thunderbolt・PCIe のリンク | 61 行とも変化なし |
| `07:00.0` の訂正可能エラー | 11 件（Physical Layer 10、Data Link Layer 1） |
| `fwupd` の起動 | なし |

### 予測と実測の照合

| 項目 | 予測 | 実測 | 一致 |
|---|---|---|---|
| FCP | 起きない | 起きない | 一致 |
| BadDLLP の件数/5 秒 | 500〜1,100 | 629〜988 | 一致 |
| StreamDeliveredFrameCount − 180000 | +288〜+295 | +290〜+293 | 一致 |
| InDroppedDma の増分 | 0（`fwupd` の起動がない場合） | 0（起動なし） | 一致 |
| 無効になる回の有無 | なし | なし | 一致 |

1 回目の InDroppedDma について: `fwupd` が起動しなかった 2 回目では 0 だった。1 回目の推測（`fwupd` の影響）と矛盾しないが、1 回ずつの比較なので確定ではない。

## B の 3 回目 `swap-B-50fps-try3`

### 直前予測（開始前に記録）

| 項目 | 予測 |
|---|---|
| FCP | 起きない（A と同じ割合なら 1 時間で約 38 %） |
| BadDLLP の件数/5 秒 | 550〜1,050（1・2 回目: 569〜996） |
| StreamDeliveredFrameCount − 180000 | +288〜+295 |
| InDroppedDma の増分 | 0（回の間に `fwupd.service` が起動した場合は 1 以上もありうる） |
| 無効になる回の有無 | なし |

### 実行（2026-12-22 13:37:26〜14:37:26）

`results/swap-B-50fps-try3.json`、`-aux.tsv`（61 行）、`-dropped.tsv`（360 行）、`-kern.log`、`-stdout.log`。スクリプトは exit code 0。開始前の 13:37:14 に 8 台とも Slave。

### 結果: 有効、FCP なし

| 項目 | 値 | 判定 |
|---|---|---|
| FCP・Uncorrectable、`07:00.0` の Fatal | 0 件 | — |
| `invalid` / `error` / `counters_missing` | すべて空 | 該当なし |
| (a) リンクの断 | 0 件（carrier_changes の増分 0） | 該当なし |
| (c) StreamDeliveredFrameCount の増分 | 180290〜180293（下限 179820） | 該当なし |
| (d) RX | 4096（TX 4096） | 該当なし |
| (g) GevSCPSPacketSize（始まり／終わり） | 8 台とも 9000 / 9000 | 該当なし |
| (f) 設定の戻し | `unrestored` `stop_failed` `errors` 8 台とも空 | 該当なし |

有効な取り込み時間: 3600 秒。合計 10800 / 25200 秒。

判定に使わず記録するもの:

| 項目 | 値 |
|---|---|
| InDroppedDma | 増分 0（累計は 12 のまま） |
| StreamResendRequestedPackets・StreamPacketLossFrameCount・StreamLostFrameCount | 8 台とも 0 |
| InErrors、softnet の dropped、Udp の InErrors・RcvbufErrors | 0 |
| BadDLLP の件数/5 秒（720 区間） | 最小 92（開始直後の区間。これを除くと 527）、中央値 728.5、平均 727、最大 1067 |
| `06:01.0` の BadDLLP の累計 | 1053653 → 1579638 |
| PHY / MAC の温度 | 最高 65.5 ℃ / 64.4 ℃ |
| Thunderbolt・PCIe のリンク | 61 行とも変化なし |
| `07:00.0` の訂正可能エラー | 15 件（Physical Layer 14、Data Link Layer 1） |
| `fwupd` | `fwupd.service` の起動なし。定期の `fwupd-refresh` だけ 13:57:38 に起動 |

### 予測と実測の照合

| 項目 | 予測 | 実測 | 一致 |
|---|---|---|---|
| FCP | 起きない | 起きない | 一致 |
| BadDLLP の件数/5 秒 | 550〜1,050 | 92〜1,067 | **外れた**（720 区間のうち 5 区間） |
| StreamDeliveredFrameCount − 180000 | +288〜+295 | +290〜+293 | 一致 |
| InDroppedDma の増分 | 0（`fwupd.service` の起動がない場合） | 0（起動なし） | 一致 |
| 無効になる回の有無 | なし | なし | 一致 |

**BadDLLP が外れた 5 区間の調査**:

- 13:37:26 の 92: 取り込みの開始（13:37:26）と同時に終わった最初の区間。受信していない時間を含むので少ない
- 14:13:14 の 533、14:13:34 の 547、14:14:34 の 527、14:19:50 の 1067: 予測の幅を最大 23 件外れた。14:13〜14:14 の前後のカーネルログ・システムログに、対応する出来事は見つからなかった。原因は特定していない
- 予測の幅は 1・2 回目の最小と最大に約 20〜50 を足しただけで、狭すぎた。中央値（711、745.5、728.5）は 3 回でほぼ同じで、値は A の 50 fps の有効な回の予測の幅（400〜1,500）に入る
- 判定（FCP の有無、有効・無効）には影響しないので、次の回に進む。次の予測は、開始直後の区間を除き、幅を広げる

## B の 4 回目 `swap-B-50fps-try4`

### 直前予測（開始前に記録）

| 項目 | 予測 |
|---|---|
| FCP | 起きない（A と同じ割合なら 1 時間で約 38 %） |
| BadDLLP の件数/5 秒（開始直後の 1 区間を除く） | 最小〜最大が 450〜1,200 の中、中央値 690〜770 |
| StreamDeliveredFrameCount − 180000 | +288〜+295 |
| InDroppedDma の増分 | 0（回の間に `fwupd.service` が起動した場合は 1 以上もありうる） |
| 無効になる回の有無 | なし |

### 実行（2026-12-22 14:38:24〜15:20:43、致命的エラーで中止）

T0 から約 2539 秒（42 分 19 秒）で `06:01.0` に致命的エラーが起き、NIC が止まった。15:20:49 の少し後に SIGINT で取り込みを止めた。

```
15:20:43.582685 pcieport 0000:00:07.0: AER: Uncorrectable (Fatal) error message received from 0000:06:01.0
15:20:43.582923 pcieport 0000:06:01.0: PCIe Bus Error: severity=Uncorrectable (Fatal), type=Data Link Layer, (Receiver ID)
15:20:43.583088 pcieport 0000:06:01.0:   device [8086:15c0] error status/mask=00000010/00000000
15:20:43.583235 pcieport 0000:06:01.0:    [ 4] DLP                    (First)
15:20:43.583367 atlantic 0000:07:00.0: AER: can't recover (no error_detected callback)
15:20:43.758724 pcieport 0000:06:01.0: AER: Downstream Port link has been reset (0)
15:20:43.758945 pcieport 0000:06:01.0: AER: device recovery failed
```

記録: `results/swap-B-50fps-try4.json`、`-aux.tsv`、`-dropped.tsv`、`-kern.log`、`-stdout.log`、`-fatal-kern.log`（前後約 10 秒の全文）、`adapter-B-after-dlp.txt`（15:21:30 の状態）。`sudo lspci` は 2026-12-23 08:50 にユーザーが取得（下の節）。

### 結果: FCP ではない致命的エラー（DLP）

| 項目 | A の FCP（3 回） | 今回（B） |
|---|---|---|
| 検出した場所 | `06:01.0` | 同じ |
| 重さ | Uncorrectable (Fatal) | 同じ |
| 種類 | `[13] FCP`（Transaction Layer） | **`[ 4] DLP`（Data Link Layer）** |
| 復旧 | `device recovery failed`、NIC が止まる | 同じ |

- criteria の用語「FCP」は `[13] FCP` が出ることなので、**この回は Q1 の「起きた」に文言どおりには当たらない**。段 (1) criteria 4.4 の「FCP 以外の訂正できないエラーが出たら、その回を止めてユーザーに報告し、扱いを相談する」に当たる。判定は保留し、結果を見てから基準を読み替えることはしない
- `aer_dev_fatal`: `06:01.0` は DLP 1・FCP 0、`07:00.0` は 0
- `invalid`・`error`（KeyboardInterrupt、8 台の設定を戻せなかった）は、エラーと SIGINT の結果として生じたもの
- カメラ 8 台の設定は**戻っていない**（NIC が止まり、書き込みに失敗）。元の値は `swap-B-50fps-try4.json` の `original`

エラーまでの記録:

| 項目 | 値 |
|---|---|
| BadDLLP の件数/5 秒（最初の区間を除く） | 最小 644、中央値 779、最大 1254 |
| BadDLLP の推移（約 2 分ごとの中央値） | 14:38〜15:06 は 707〜818、15:08 から 844・884・1142・1180・1169・1114、直前の区間は 1083 |
| InDroppedDma | 増分 0（累計 12） |
| PHY の温度 | 最高 65.3 ℃ |
| Thunderbolt・PCIe のリンク | エラーの前まで変化なし |
| `fwupd` | `fwupd.service` の起動なし。`fwupd-refresh` は 15:16:45（エラーの約 4 分前） |

### 予測と実測の照合

| 項目 | 予測 | 実測 | 一致 |
|---|---|---|---|
| FCP | 起きない | FCP は 0 件。別の致命的エラー DLP が 1 件 | 文言は一致、**想定外の事象** |
| BadDLLP の件数/5 秒 | 450〜1,200、中央値 690〜770 | 644〜1,254、中央値 779 | **外れた** |
| 無効になる回の有無 | なし | エラーで中止 | **外れた** |

- BadDLLP は、エラーの約 12 分前から、それまでの約 1.5 倍に増えていた。この時刻に対応する出来事はログに見つからない。A の 50 fps の範囲（約 600〜1,450）には入る。過去の FCP では直前の増加がない回もあり、前触れとは言えない
- 推測（確かめていない）: DLP と FCP は、同じ区間のリンク制御パケット（DLLP）の異常が違う形で検出されたもので、根が同じ可能性がある

### 再起動の前の `sudo lspci -vvv`（2026-12-23 08:50、ユーザーが取得）

`results/lspci-B-after-dlp-06-01.0.txt`、`lspci-B-after-dlp-07-00.0.txt`。

- `06:01.0`: UESta は DLP のみ（FCP は立っていない）
- `07:00.0`: Control `Mem- BusMaster-`、BAR 3 つとも `[disabled]`。A の FCP の後と同じく、設定空間が初期値に戻ったまま

### OS を再起動しない復旧（2026-12-23 08:53〜08:55、ユーザーが実行）: 成功

```
sudo systemctl stop phc2sys-gm ptp4l-gm
echo 1 | sudo tee /sys/bus/pci/devices/0000:07:00.0/remove
sleep 3
echo 1 | sudo tee /sys/bus/pci/rescan
sleep 10
ip -br addr show enp7s0
sudo systemctl start ptp4l-gm phc2sys-gm
```

| 項目 | 復旧の後 |
|---|---|
| PC の起動時刻 | 2026-12-22 11:31:25 のまま（再起動なし） |
| 認識 | 08:54:33 に `07:00.0` を再検出、08:54:39 `link change old 0 new 10000` |
| NIC | enp7s0、10.10.10.101/24、10 Gb/s、ファームウェア 3.1.121 |
| PCIe のリンク | 4 か所とも交換の後と同じ |
| サービス | ptp4l-gm・phc2sys-gm とも active、phc2sys は s2 |
| カメラ | 8 台とも ping 応答あり、08:55:11 に 8 台とも Slave |
| 初期値に戻ったもの | RX 2048、IRQ 196〜205 は `0-23` |
| 新しい致命的エラー | なし（`06:01.0` の累計 1 は 12-22 の DLP） |

- README・investigation の「PC を再起動するまで戻らない」は、ほかの方法を試さずに書いたもので、正しくない。訂正が要る
- 成功は 1 回だけ。FCP の後でも同じ方法で戻るか、復旧の後に 8 台・50 fps の受信が安定するかは確かめていない


### L2SW のログ（2026-12-23、ユーザーが `show logging buffered` を取得）: 照合は不成立、結論なし

L2SW のポート 0/9 が PC の NIC の対向。0/9 に `Link Down ... 0x40(Local Fault)` が 17 回ある。

- L2SW の時計は設定されておらず、実時刻が分からない。**このログからは、致命的エラーとの関係について何も結論しない**
- 一度、PC のリンク復帰 1 回と L2SW の最新の `Link Up` を同じ出来事と仮定してずれを決め、「17 回すべて PC の操作と一致」「致命的エラーの時刻に記録なし」としたが、取り下げた（ユーザーの指摘）。理由: ずれが仮定であること、最大で約 8 秒の差を時計の進みの差と後から説明したこと、PC 側に対応するリンク断の記録がないものを PC の停止・起動によるものと後から説明したこと、一致とみなす幅を先に決めていなかったこと
- 今後: L2SW の時計を合わせてから、次に起きたエラーで照合する。一致とみなす幅は先に決める

### 時刻の配信の準備: chrony の導入（2026-12-23 09:10、ユーザーが実行）

目的: L2SW の時計を PC に合わせ、次の致命的エラーで L2SW のログを照合できるようにする。**次の実験からは、この構成を固定条件とする**（12-22 までの回は systemd-timesyncd）。

- chrony 4.5 を導入。`systemd-timesyncd` は削除された。`/etc/chrony/sources.d/synchrocap.sources`（ntp.nict.jp prefer、ntpsv.cii.u-fukui.ac.jp）、`/etc/chrony/conf.d/synchrocap-server.conf`（allow 10.10.10.0/24）、ufw は enp7s0 の UDP 123 を許可（ルールの中身は未確認）
- 時刻源（09:11）: 応答があるのは Ubuntu の pool の 1 台（選択中）と大学のサーバー。NICT（2001:df0:232:eea0::fff4）は応答なし
- PC から自分の 10.10.10.101:123 への問い合わせに stratum 2 で応答。L2SW からの到達は未確認
- 導入の直後（09:10:39）、システム時計の修正で PHC のずれが最大 145 µs になり、約 17 秒で 5 µs 以内に戻った。09:11 にカメラ 8 台とも Slave、カメラの時刻と PC の差は ±0.11 ms 以内（読み取りの幅 0.4〜0.6 ms）
- カーネルの TAI−UTC が 37 秒に設定された。phc2sys は `-O 0` の指定があり、カメラの時刻は UTC のまま（上の実測）

chrony の設定の変更（2026-12-23 09:14、ユーザーが実行。上の構成を置き換える。次の実験の固定条件はこちら）:

- 理由（ユーザー）: 福井大学の内部から外部への UDP の通信は禁止されている。この PC は学外にも持ち出し、その場合は大学の NTP サーバーを使えない
- 時刻源: `ntpsv.cii.u-fukui.ac.jp`（prefer）と `ntp.nict.jp`。Ubuntu の既定の pool 4 行は無効（元のファイルは `/etc/chrony/chrony.conf.orig`）。`local stratum 10` を追加（時刻源がないときも PC の時計で配信する）
- 09:14:56 の確認: 大学のサーバーを選択（stratum 2、Leap Normal）、10.10.10.101:123 は応答あり、カメラ 8 台とも Slave
- chrony の再起動の直後（09:14:28）、PHC のずれが最大 372 µs になり、その後 5 µs 以内に戻った。**取り込み・録画の間は chrony を再起動しない**
- 未確認: 学外での NICT への切り替わり、L2SW からの到達

L2SW の時刻の設定（2026-12-23 09:20、ユーザーが実行）:

- NTP サーバー 10.10.10.101、タイムゾーン JST（UTC+9）。`show clock` は `09:20:53 JST Dec 23 2026`、`Time source is NTP`。`sntp server` はこのファームウェア（13.0.7.7）では使えない（`Unrecognized command`）
- 09:21:11 に PC から L2SW（10.10.10.254:123）へ問い合わせ、時刻の差は 0.7〜1.1 ms（5 回）。5 回目に stratum 3、参照先 10.10.10.101。leap は 3（同期の直後で、落ち着く前）
- L2SW のログの時刻は 1 秒単位。照合で一致とみなす幅は、次の実験の criteria で先に決める
- L2SW の設定の保存（`write memory`）は未確認

L2SW のポート 0/9 のカウンタ（2026-12-23 09:21 より後、ユーザーが `show interface 0/9` を取得）:

- カウンタの起点は 6 日 18 時間 2 分 55 秒前（2026-12-16 15:20 ごろ）。致命的エラー 4 回（12-17、12-18、12-22 の 2 回）をすべて含む
- 受信エラー 0、受信の破棄 0、送信エラー 0、送信の破棄 0。送信 3335394330、受信 7438417 パケット。Number of link down events 17、Link Flaps 0
- 言えること: L2SW が PC からの受信でエラーを検出したことも、PC への送信を破棄したこともない
- 言えないこと: PC 側の受信でのエラー（PC のカウンタで見る。有効な 1〜3 回目は InErrors 0）、PAUSE フレームの件数（表示にない）、リンク断 17 回の原因
