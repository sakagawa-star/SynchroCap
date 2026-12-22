# 実験ログ: 段 (1) 受信の量を下げると FCP は起きなくなるか

- 案件: bug-012
- criteria: `criteria.md`（2026-12-21 ユーザー承認、criteria lock）
- 取り込みのスクリプト: `tools/inv003_rx_ring_capture.py`（`--fps` を追加。テスト結果は `tests/results/bug-012_test_result.txt`、192 passed / 1 skipped）

## 有効な取り込み時間の合計

| 回 | 結果 | 有効な秒数 | 合計 |
|---|---|---|---|
| `s1-30fps-try1`（12-21 17:57〜18:57） | 有効、FCP なし | 3600 | 3600 / 25200 |
| `s1-30fps-try2`（12-22 08:22〜09:01） | FCP が起きた回（T0 から約 2331 秒） | — | 本実験は終了（判定: 起きた） |

## 開始前の準備（2026-12-21）

この起動（2026-12-18 16:34:42 起動）の中で、criteria 3 章の準備を行った。

| 項目 | 前の値 | 後の値 | 確かめ方 |
|---|---|---|---|
| 1. 受信リングの RX | 2048 | 4096 | `ethtool -g enp7s0` の Current hardware settings。ユーザーが `sudo ethtool -G enp7s0 rx 4096` を実行 |
| 2. IRQ 196〜205 の `smp_affinity_list` | `0-23` | `0-7` | `/proc/irq/{196..205}/smp_affinity_list`。ユーザーが sudo で設定 |
| 3. enp7s0 のリンク | — | 10000 | `journalctl -k`: 12-21 17:56:16 `link change old 10000 new 0`、17:56:21 `link change old 0 new 10000`（リングの変更によるリンクの断と復帰） |
| 3. ptp4l-gm | — | MASTER | `journalctl -u ptp4l-gm`: 12-21 17:56:29 `LISTENING to MASTER`、`assuming the grand master role` |
| 4. カメラ 8 台の PtpStatus | — | — | スクリプトが開始時に Slave であることを確かめる |

起動スクリプト `~/bin/start_camera_aurora2.sh` は同じ IRQ・RX の設定をするが、最後に SynchroCap を起動するため使わなかった（測定中は SynchroCap を動かさない）。

### 準備中に見えた、NIC の経路の外の訂正可能エラー

- `pcieport 0000:00:06.4`（Intel `[8086:ae4f]`、先は `04:00.0` Samsung NVMe SSD）で `severity=Correctable, type=Physical Layer`、`[ 0] RxErr` が出ている
- 件数: この起動（12-18 16:34:42〜12-21 17:56）で 2815 件。前の起動（`journalctl -k -b -1`）でも 1318 件
- NIC の経路（`00:07.0` → `05:00.0` → `06:01.0` → `07:00.0`）ではない。本実験の判定には使わない。記録のみ

## 1 回目 `s1-30fps-try1`

### 直前予測（2026-12-21、開始前に記録）

予測の元:
- inv-003 の 50 fps・RX 4096 以外も含めた 1 時間の有効な回（`1-1-2048-try2`、`1-1-2048-try3`、`1-2-4096-try3`、`1-3-8184-try3`）で、StreamDeliveredFrameCount − 期待フレーム数は全カメラ +290〜+294（約 5.8〜5.9 秒分）。InDroppedDma の増分は 0
- 推測: この差は時間のずれ（約 5.8〜5.9 秒）によるもので、fps に比例する。30 fps なら +174〜+177 程度
- 基準の起きやすさ（7.37 Gb/s で 4.18 時間に 2 回、λ ≈ 0.48/時）がそのまま当てはまるなら、1 時間で FCP が 1 回以上起きる確率は 1 − e^−0.48 ≈ 38 %

| 項目 | 予測 |
|---|---|
| FCP | 起きない（H1 が正しい場合。H1 が誤りで基準の割合のままなら約 38 % で起きる） |
| BadDLLP の件数/5 秒 | 400〜1,000（4.42 Gb/s は、2026-10 の 3.0〜3.5 Gb/s の最大 709 件と inv-003 の 7.37 Gb/s の 600〜1,450 件の間） |
| カメラごとの StreamDeliveredFrameCount − 期待フレーム数 | +170〜+180（8 台とも） |
| InDroppedDma の増分 | 0 |
| 無効になる回の有無 | なし |

### 実行（2026-12-21 17:57〜18:57）

- 補助記録 `results/s1-30fps-try1-aux.tsv`（17:57:27〜18:57:30、61 行）、カーネルログ `results/s1-30fps-try1-kern.log`、スクリプトの出力 `results/s1-30fps-try1-stdout.log`、結果 `results/s1-30fps-try1.json`
- スクリプトは exit code 0 で終わり、`saved: .../s1-30fps-try1.json` を出した。その後、終了時に `Exception ignored in: <function Sink.__del__ ...>` `RuntimeError: Library.init was not called` が 25 回出た（Python の終了時の後片付けでの例外。JSON の保存の後で、結果には入っていない）。inv-003 の回で同じものが出ていたかは、標準出力を保存していないため分からない

### 結果: 有効

criteria 4.3（FCP が起きなかった回、inv-003 criteria の (a)〜(h) を読み替え）:

| 項目 | 値 | 判定 |
|---|---|---|
| FCP・訂正できないエラー | 0 件（カーネルログ、`07:00.0` の Fatal の累計 0 のまま） | — |
| `invalid` / `error`（JSON） | `[]` / 空 | 該当なし |
| (a) `carrier_changes` | 0 | 該当なし |
| (c) StreamDeliveredFrameCount の増分 / 期待フレーム数 | 108041〜108043 / 108000（計数秒数 3600.0）。下限 107892 以上 | 該当なし |
| (d) RX | 4096（TX 4096） | 該当なし |
| (g) GevSCPSPacketSize（区間の始まり／終わり） | 8 台とも 9000 / 9000 | 該当なし |
| (f) 設定の戻し | `unrestored` `stop_failed` `errors` 8 台とも空 | 該当なし |
| (h) 読めなかったカウンタ | `counters_missing` 空 | 該当なし |
| PtpStatus | 8 台とも Slave | — |

有効な取り込み時間: 3600 秒。合計 3600 / 25200 秒。

判定に使わず記録するもの:

| 項目 | 値 |
|---|---|
| InDroppedDma、InErrors、softnet の dropped、Udp の InErrors・RcvbufErrors | すべて 0 |
| IC4 の StreamPacketLossFrameCount・StreamResendRequestedPackets・StreamLostFrameCount | 8 台とも 0 |
| BadDLLP の件数/5 秒（`aer_ratelimit: N callbacks suppressed`、17:57:30〜18:57:20 の 714 区間） | 最小 194、中央値 246、平均 247、最大 595（18:31:50 の 1 区間のみ 400 超） |
| `06:01.0` の BadDLLP の累計（補助記録） | 159 → 182029 |
| PHY / MAC の温度 | 65.27〜65.70 ℃ / 約 60.8〜61.2 ℃ |
| Thunderbolt・PCIe のリンク | 61 行とも 20 Gb/s × 2、`00:07.0` 2.5 GT/s x4、`06:01.0` `07:00.0` 8 GT/s x2 のまま |
| `07:00.0` の訂正可能エラー | 5 件: Physical Layer (Receiver ID) が 17:57:34・18:07:23・18:19:38・18:53:16、Data Link Layer (Transmitter ID) が 18:10:29 |

### 予測と実測の照合

| 項目 | 予測 | 実測 | 一致 |
|---|---|---|---|
| FCP | 起きない | 起きない | 一致 |
| BadDLLP の件数/5 秒 | 400〜1,000 | 194〜595（中央値 246） | 外れた（低い） |
| StreamDeliveredFrameCount − 期待フレーム数 | +170〜+180 | +41〜+43 | 外れた（低い） |
| InDroppedDma の増分 | 0 | 0 | 一致 |
| 無効になる回の有無 | なし | なし | 一致 |

外れた 2 項目の原因:

- **StreamDeliveredFrameCount の差**: 予測は「50 fps での +290〜+294 は約 5.8〜5.9 秒の時間のずれで、fps に比例する」という推測から立てた。実測では、3600 秒で受けたフレームは 50 fps で約 180292（`1-2-4096-try3` の 05520125: 区間の始まり 23 → 読み取り 180315）、30 fps で約 108043（05520125: 13 → 108056）。秒数は同じ 3600 秒なので、差は時間のずれではなく、実際のフレームレートが設定よりわずかに高いこと（50 fps で約 +0.16 %、30 fps で約 +0.04 %）による。カメラが読み戻した AcquisitionFrameRate はどちらも設定どおり（50.0 / 30.0）で、なぜ実際のレートが高いかは分かっていない。予測の推測が誤りだった。(c) は下限（99.9 %）だけを見るので、有効・無効の判定には影響しない
- **BadDLLP**: 予測の下限 400 は、2026-10 の 3.0〜3.5 Gb/s での**最大** 709 件を目安にして置いた。最大値を下限の目安にしたのが誤りだった。4.42 Gb/s での実測は 2026-10 の値・inv-003 の 7.37 Gb/s の値（600〜1,450）より低い。判定には使わない

どちらも判定の前提（FCP の有無、有効・無効の条件）には関わらないので、次の回に進んでよいと判断する。次の回の予測は、この回の実測から立てる。

## 2 回目 `s1-30fps-try2`

### 開始前の確認（2026-12-22 08:22）

criteria 3 章のとおり、同じ起動の中の 2 回目以降なので、変わっていないことだけを確かめた。

- 起動時刻は 2026-12-18 16:34:42 のまま（再起動なし）
- `ethtool -g enp7s0` の RX: 4096
- IRQ 196〜205 の `smp_affinity_list`: すべて `0-7`
- 12-21 18:57 以降、カーネルログに `link change`・Uncorrectable・FCP はない

### 直前予測（2026-12-22、開始前に記録）

予測の元: 1 回目 `s1-30fps-try1` の実測（同じ条件）。

| 項目 | 予測 |
|---|---|
| FCP | 起きない（1 回目と同じ。基準の割合のままなら 1 時間で約 38 %） |
| BadDLLP の件数/5 秒 | 190〜600（1 回目: 194〜595、中央値 246） |
| カメラごとの StreamDeliveredFrameCount − 期待フレーム数 | +40〜+45（1 回目: +41〜+43） |
| InDroppedDma の増分 | 0 |
| 無効になる回の有無 | なし |

### 実行（2026-12-22 08:22:29〜09:01:20 の FCP で中断）

- T0（取り込みの開始）: 2026-12-22 08:22:29.22（`results/s1-30fps-try2.json` の `t0`）
- 09:01:20 に FCP。T0 から約 2331 秒。カーネルログの監視（`results/s1-30fps-try2-kern.log`）で検出した
- criteria 4.2 の 4 のとおり、スクリプト（PID 703093）に SIGINT を送って止めた。スクリプトは exit code 1 で終わり、`results/s1-30fps-try2.json` を保存した。終了時に 1 回目と同じ `Sink.__del__` の例外が出た
- 補助記録とカーネルログの監視を止めた。FCP の前後のカーネルログ（09:01:05〜09:01:40、131 行）を `results/s1-30fps-try2-fcp-kernel.txt` に保存した
- スクリプトの進み具合の表示は 2280 秒（8 台とも 68438〜68453 フレーム）が最後。FCP の後、`ethtool -S enp7s0` の InPackets は 372849515 のまま増えない（3 秒の間隔で 2 回読んだ）

カーネルログ（`results/s1-30fps-try2-fcp-kernel.txt` から、訂正可能エラーの行を除いて抜き出し）:

```
12月 22 09:01:18 aurora2 kernel: aer_ratelimit: 395 callbacks suppressed
12月 22 09:01:20 aurora2 kernel: pcieport 0000:00:07.0: AER: Uncorrectable (Fatal) error message received from 0000:06:01.0
12月 22 09:01:20 aurora2 kernel: pcieport 0000:06:01.0: PCIe Bus Error: severity=Uncorrectable (Fatal), type=Transaction Layer, (Receiver ID)
12月 22 09:01:20 aurora2 kernel: pcieport 0000:06:01.0:    [13] FCP                    (First)
12月 22 09:01:20 aurora2 kernel: atlantic 0000:07:00.0: AER: can't recover (no error_detected callback)
12月 22 09:01:20 aurora2 kernel: pcieport 0000:06:01.0: AER: Downstream Port link has been reset (0)
12月 22 09:01:20 aurora2 kernel: pcieport 0000:06:01.0: AER: device recovery failed
12月 22 09:01:31 aurora2 kernel: atlantic 0000:07:00.0 enp7s0: PTP Timeout. Clearing Tx Timestamp SKBs
```

並びは inv-003 の `1-3-8184-try1`（2026-12-17）・`2-1-4096-try1`（2026-12-18）の FCP と同じ。

### 結果: FCP が起きた回（criteria 4.3）

FCP より前の固定条件の違反の有無:

| 項目 | 値 | 違反 |
|---|---|---|
| 区間の始まりの GevSCPSPacketSize | 8 台とも 9000 | なし |
| PtpStatus | 8 台とも Slave | なし |
| RX（JSON の `ring`） | 4096（TX 4096） | なし |
| IRQ の `smp_affinity_list`（JSON の `nic_conf`） | 196〜205 すべて `0-7` | なし |
| 3 章の準備で確かめた値 | 2 回目の開始前の確認のとおり | なし |

JSON の `invalid` は (f) のみ: `途中で異常終了: KeyboardInterrupt`（SIGINT）と、8 台の `戻せなかったプロパティ`（AcquisitionFrameRate・ExposureTime・ExposureAuto・Height・Width・PixelFormat・TriggerMode）。どちらも FCP の結果として生じたもので、criteria 4.3 により除外の理由にしない。よってこの回は「FCP が起きた回」。「条件外での発生」ではない。

判定に使わず記録するもの:

| 項目 | 値 |
|---|---|
| T0 から FCP までの秒数 | 約 2331 秒 |
| FCP の直前の BadDLLP の件数/5 秒 | 395（09:01:18）。その前は 379（09:01:13）、403（09:01:08） |
| BadDLLP の件数/5 秒（08:22:30〜09:01:20 の 465 区間） | 最小 354、中央値 498、平均 492、最大 770 |
| `06:01.0` の BadDLLP の累計（補助記録） | 409404（09:00:25）→ 413759（09:01:25） |
| PHY / MAC の温度 | PHY 62.90〜63.08 ℃（FCP の前）。09:01:25 の行で PHY は空、MAC は 164973（FCP の後で NIC から正しく読めていない） |
| Thunderbolt・PCIe のリンク（補助記録） | 09:01:25 の行まで 20 Gb/s × 2、`00:07.0` 2.5 GT/s x4、`06:01.0` `07:00.0` 8 GT/s x2 のまま |
| `07:00.0` の訂正可能エラー（08:22:30〜09:01:20） | 0 件 |
| `07:00.0` の Fatal の累計（補助記録） | 0（09:01:25 の行まで） |

### 予測と実測の照合

| 項目 | 予測 | 実測 | 一致 |
|---|---|---|---|
| FCP | 起きない | 起きた（T0 から約 2331 秒） | 外れた |
| BadDLLP の件数/5 秒 | 190〜600 | 354〜770（中央値 498） | 外れた（中央値は範囲内、最大が上に出た。1 回目の中央値 246 の約 2 倍） |
| StreamDeliveredFrameCount − 期待フレーム数 | +40〜+45 | 取れない（FCP で中断） | — |
| InDroppedDma の増分 | 0 | 取れない（FCP で中断） | — |
| 無効になる回の有無 | なし | (f) のみ。FCP の結果として生じたもので、FCP が起きた回として扱う | — |

### 段 (1) の判定（criteria 6 章）

**起きた**: 「FCP が起きた回」が 1 回（`s1-30fps-try2`）。受信の量を 4.42 Gb/s（8 台・30 fps）に下げても FCP は起きた。

- 有効な回の取り込み時間: `s1-30fps-try1` の 3600 秒。`s1-30fps-try2` の FCP までの約 2331 秒を合わせて、4.42 Gb/s での取り込みは約 5931 秒（約 1.65 時間）で FCP 1 回
- criteria 4.1 により、本実験はここで終える

### 再起動の前の `sudo lspci -vvv`（2026-12-22 10:05、ユーザーが取得）

`results/s1-30fps-try2-lspci-0601.txt`、`results/s1-30fps-try2-lspci-0700.txt`。比べた相手は、2026-12-18 の FCP（inv-003 の `2-1-4096-try1`、50 fps）の後に取った `docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/results/2-1-4096-try1-lspci-0601.txt` と `2-1-4096-try1-lspci-0700.txt`。

| 機器 | 項目 | 今回（30 fps） | 2026-12-18（50 fps） |
|---|---|---|---|
| `06:01.0` | UESta | FCP のみ `+` | 同じ |
| `06:01.0` | First Error Pointer | 0d（FCP） | 同じ |
| `06:01.0` | HeaderLog | `40000020 070006ff f7e7b600 ffffffff` | `40000020 070006ff f0ac9780 7a80787c` |
| `06:01.0` | DevSta の FatalErr | `+` | `-` |
| `06:01.0` | CESta の BadTLP | `-` | `+` |
| `07:00.0` | Control | `Mem- BusMaster-`、BAR は disabled | 同じ |
| `07:00.0` | UESta | CmpltTO+、UnsupReq+ | 同じ |
| `07:00.0` | HeaderLog | `40000001 0000000f 66447cd0 00000000` | `40000001 0000000f 66447d90 00000000` |
| `07:00.0` | CESta の RxErr | `-` | `+` |
| 両方 | LnkSta / ASPM | 8 GT/s x2 / Disabled | 同じ |

- `06:01.0` の HeaderLog の先頭 2 語は 2 回とも同じ。`07:00.0`（NIC）から上流への 128 バイトのメモリ書き込み（MWr、長さ 0x20 DW）で、NIC の DMA にあたる。違うのは書き込み先のアドレスとその次の語だけ
- `07:00.0` の HeaderLog は、ホストから NIC の BAR0（`66440000`〜、64 KB）への書き込み。NIC の Mem が無効になっているので、リンクのリセットの後に出たものと考える（推測。2026-12-18 と同じ読み方）
- 推測: 量を下げても、記録に残ったエラーの種類とパケットの種類は 50 fps のときと同じなので、同じ不具合が起きたと考える

### 再起動の後（2026-12-22 10:14 に確認）

- PC の起動は 2026-12-22 10:10:17（ユーザーが再起動）。カーネルは 7.0.0-44-generic
- enp7s0: 10:10:30 `link change old 0 new 10000`。この起動で Uncorrectable・FCP はない
- ptp4l-gm: 10:10:37 `LISTENING to MASTER`。カメラ 8 台とも PtpStatus Slave、GevSCPSPacketSize 9000
- RX は 2048 に戻っている（次の実験の前に設定し直す。IRQ の割り当ては読んでいない）
- カメラ 8 台の設定は**まだ戻していない**（ユーザーの承認待ち）。`restore_cams.py` の `--dry` で読んだ値: 8 台とも AcquisitionFrameRate 30（元 15）、ExposureAuto Off（元 Continuous）、ExposureTime 10000（元 333、05520129 のみ 8592）。Width・Height・PixelFormat・TriggerMode は元の値と同じ

### カメラの設定を戻した（2026-12-22 10:25、ユーザー承認済み）

- `restore_cams.py` に `results/s1-30fps-try2.json` を渡して実行した。書き込みの失敗は 0 件
- 書き込みの後に `--dry` で読み直した値: 8 台とも AcquisitionFrameRate 15、ExposureAuto Continuous、ExposureTime 333（05520129 のみ 8592）。Width・Height・PixelFormat・TriggerMode も元の値と同じ
- 8 台とも PtpStatus Slave、GevSCPSPacketSize 9000
