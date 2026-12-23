# bug-012: カメラ 8 台の受信中（50 fps・30 fps）に、Thunderbolt 接続の NIC が PCIe の致命的エラー（FCP）で止まる

- **Status**: In Progress
- **Type**: Bug
- **作成日**: 2026-12-18
- **進み具合**: 切り分けの段 (1)（受信の量）が終わった（2026-12-22）。30 fps（約 4.42 Gb/s）に下げても FCP は起きた。次は、段 (2)（ドライバ）の前に、アダプタを同じ型の予備に替えて FCP が起きるかを調べる（`experiments/adapter-swap/criteria.md`）。詳細は `investigation.md`「段 (1) の結果」
- **関連要求**: `docs/requirements.md` §2.1 PTP 構成（PC が PTP グランドマスター）。カメラの映像の受信も同じ NIC で行う
- **関連案件**: inv-003（発見の経緯。受信バッファの実験の途中で 2 回起きた。本案件の結果を待って On Hold）、bug-010（同じ NIC のドライバに DKMS のパッチを当てている）

## 概要

開発機（aurora2）で、カメラ 8 台（1920 × 1200、BayerGR8）を 50 fps（映像だけで約 7.37 Gb/s）または 30 fps（約 4.42 Gb/s）で受信していると、
Thunderbolt 接続の NIC（enp7s0）の経路にある PCIe のブリッジ `0000:06:01.0` が、訂正できない致命的エラー FCP（Flow Control Protocol Error）を受ける。
atlantic ドライバは PCIe のエラーから復旧する処理を持たないため（`can't recover (no error_detected callback)`）、NIC はそのまま止まる。

止まった後は:

- enp7s0 は `ip link` では UP のままだが、受信が止まる（`ethtool -S` の InPackets が増えない）
- PHC が読めなくなり、phc2sys が s0 で異常なオフセットを出す（PTP グランドマスターとして働かない）
- NIC の設定空間が初期値に戻ったまま（`Control: Mem- BusMaster-`、BAR が `[disabled]`）。そのままでは戻らない。PC の再起動のほか、NIC を認識し直す方法でも戻った（2026-12-23、DLP の後に 1 回成功。手順は `experiments/adapter-swap/experiment_log.md`「OS を再起動しない復旧」。FCP の後では未確認）

FCP は 2026-12-22 までに 3 回起きた（50 fps で 2 回、30 fps で 1 回）。このほか、同じ型の予備のアダプタでも、2026-12-22 15:20（50 fps）に同じ `06:01.0` で別の致命的エラー DLP（Data Link Protocol Error）が 1 回起き、NIC が同じように止まった（`experiments/adapter-swap/experiment_log.md`）。

SynchroCap で同じ条件の録画をしたときにも起こりうる（SynchroCap では確かめていない）。

### 環境

| 項目 | 値 |
|------|-----|
| PC | Alienware 16X Aurora（ノートPC）、aurora2、Core Ultra 9 275HX |
| NIC | StarTech.com TB310G2（Thunderbolt 3 接続の 10GbE アダプタ、`thunderbolt 0-1`）。中身は JHL6240（Thunderbolt 3 ブリッジ）と AQC107S。enp7s0、FW 3.1.121 |
| PCIe の経路 | `00:07.0`（PC の TB4 ルートポート、2.5 GT/s x4）→ `05:00.0`（JHL6240、2.5 GT/s x4）→ **`06:01.0`**（JHL6240 の下流ポート `[8086:15c0]`、8.0 GT/s x2）→ `07:00.0`（AQC107、8.0 GT/s x2。NIC は x4 まで対応）。カーネルは起動時に「8.000 Gb/s available PCIe bandwidth, limited by 2.5 GT/s PCIe x4 link at 0000:00:07.0」と出す |
| Thunderbolt のリンク | 20 Gb/s × 2 レーン、generation 3（`/sys/bus/thunderbolt/devices/0-1/`） |
| ドライバ | atlantic の修正版（bug-010 の DKMS `atlantic-ptpfix-7.0.0-44.44`、srcversion `1F0782E00FFA52111CF4E39`） |
| カーネル | 7.0.0-44-generic（`linux-image-7.0.0-44-generic` 7.0.0-44.44~24.04.1） |
| ASPM | `06:01.0`・`07:00.0` とも `LnkCtl: ASPM Disabled`（2026-12-18 の `lspci -vvv`） |
| ネットワーク | enp7s0（MTU 9126）→ L2SW（PoE）→ カメラ 8 台（05520125、05520126、05520128、05520129、09620700、41520554、41520556、41520557） |
| カメラのパケットサイズ | GevSCPSPacketSize 9000（IC4 のドライバが `stream_setup` で設定する。inv-003 の調べ） |

## 再現手順

inv-003 の測るスクリプトで起きた。条件は、50 fps は inv-003 の `experiments/rx-ring-size/criteria.md` 2 章、30 fps は本案件の `experiments/reduced-load/criteria.md` 2 章のとおり。

1. `ptp4l-gm`・`phc2sys-gm` を動かし、カメラ 8 台が PtpStatus Slave であることを確かめる
2. カメラ 8 台を 1920 × 1200、BayerGR8、AcquisitionFrameRate 50（または 30）、TriggerMode Off（フリーラン）、ExposureAuto Off・ExposureTime 10000 にして、IC4 で 8 台同時に取り込む。スクリプトは次のとおり（このスクリプトが 1 と 2 の設定を行い、終わると元に戻す）:

   ```bash
   micromamba run -n SynchroCap python tools/inv003_rx_ring_capture.py --expect-rx {今の RX の値} --duration 3600 --out {出力フォルダ} --label {ラベル}
   ```

   30 fps で取り込むときは `--fps 30` を足す（省くと 50）

3. カーネルログを見る: `journalctl -k -f | grep -E 'Uncorrectable|FCP|recovery failed'`
4. 起きると、下の「観測結果」のログが出る。復旧は PC の再起動、または NIC の認識し直し（上の「概要」を参照）。復旧の後、カメラの設定はスクリプトの結果の JSON の `original` の値に戻す（スクリプトが戻せないため）

起きる割合: 50 fps の取り込みを 7 回始め、2 回で起きた（下の表）。30 fps では 2 回始め、1 回で起きた（その次の表）。何で起きる・起きないが決まるかは分かっていない。

| 取り込み（inv-003 の結果） | 開始 | 受信バッファ（RX） | 結果 |
|---|---|---|---|
| `1-1-2048-try2` | 2026-12-16 17:04:25 | 2048 | 1 時間、起きず |
| `1-2-4096-try2` | 2026-12-17 09:50:20 | 4096 | 約 3 分で止めた（別の理由）、起きず |
| `1-1-2048-try3` | 2026-12-17 11:06:15 | 2048 | 1 時間、起きず |
| `1-2-4096-try3` | 2026-12-17 12:15:23 | 4096 | 1 時間、起きず |
| **`1-3-8184-try1`** | 2026-12-17 13:24:04 | 8184 | **約 107 秒後（13:25:51）に起きた** |
| `1-3-8184-try3` | 2026-12-17 16:27:38 | 8184 | 1 時間、起きず（再起動の後） |
| **`2-1-4096-try1`** | 2026-12-18 09:46:49 | 4096 | **約 358 秒後（09:52:47）に起きた** |

30 fps の取り込み（本案件の段 (1)。`experiments/reduced-load/experiment_log.md`）:

| 取り込み | 開始 | 受信バッファ（RX） | 結果 |
|---|---|---|---|
| `s1-30fps-try1` | 2026-12-21 17:57 | 4096 | 1 時間、起きず |
| **`s1-30fps-try2`** | 2026-12-22 08:22:29 | 4096 | **約 2331 秒後（09:01:20）に起きた** |

## 観測結果

詳細は inv-003 の `experiments/rx-ring-size/experiment_log.md`（「3 回目（8184）の結果 `1-3-8184-try1`」「`1-3-8184-try1` と `try3` の違いの調査」「`2-1-4096-try1` — 無効」「過去のログに同じエラーがあるかの調査」「2026-10 の受信の中身」「カーネルとドライバの更新の時期との関係」「再起動の前の `sudo lspci -vvv`」）にある。

### カーネルログ（3 回とも同じ並び）

2026-12-22（`s1-30fps-try2`、30 fps）の写しは、本案件の `experiments/reduced-load/results/s1-30fps-try2-fcp-kernel.txt` にある。以下は 50 fps の 2 回。

2026-12-18（`2-1-4096-try1`。大量の BadDLLP の行は除く）:

```
09:52:44.199069 kernel: aer_ratelimit: 1079 callbacks suppressed
09:52:47.239000 kernel: pcieport 0000:00:07.0: AER: Uncorrectable (Fatal) error message received from 0000:06:01.0
09:52:47.239243 kernel: pcieport 0000:06:01.0: PCIe Bus Error: severity=Uncorrectable (Fatal), type=Transaction Layer, (Receiver ID)
09:52:47.239359 kernel: pcieport 0000:06:01.0:   device [8086:15c0] error status/mask=00002000/00000000
09:52:47.239448 kernel: pcieport 0000:06:01.0:    [13] FCP                    (First)
09:52:47.239539 kernel: atlantic 0000:07:00.0: AER: can't recover (no error_detected callback)
09:52:47.405182 kernel: pcieport 0000:06:01.0: AER: Downstream Port link has been reset (0)
09:52:47.405469 kernel: pcieport 0000:06:01.0: AER: device recovery failed
09:52:57.748899 kernel: atlantic 0000:07:00.0 enp7s0: PTP Timeout. Clearing Tx Timestamp SKBs
```

2026-12-17（`1-3-8184-try1`）:

```
13:25:51.923415 kernel: pcieport 0000:00:07.0: AER: Uncorrectable (Fatal) error message received from 0000:06:01.0
13:25:51.923603 kernel: pcieport 0000:06:01.0: PCIe Bus Error: severity=Uncorrectable (Fatal), type=Transaction Layer, (Receiver ID)
13:25:51.923721 kernel: pcieport 0000:06:01.0:    [13] FCP                    (First)
13:25:51.923769 kernel: atlantic 0000:07:00.0: AER: can't recover (no error_detected callback)
13:25:52.065620 kernel: pcieport 0000:06:01.0: AER: Downstream Port link has been reset (0)
13:25:52.065959 kernel: pcieport 0000:06:01.0: AER: device recovery failed
13:26:02.953562 kernel: atlantic 0000:07:00.0 enp7s0: PTP Timeout. Clearing Tx Timestamp SKBs
```

### 訂正可能なエラー（BadDLLP）との関係

- 受信している間はいつも、`06:01.0` で訂正可能なエラー BadDLLP（`severity=Correctable, type=Data Link Layer`）が出ている。inv-003 の取り込みでは 5 秒あたり約 600〜1,450 件（カーネルログの `aer_ratelimit: N callbacks suppressed` の N）。受信していないときは数件
- `1-3-8184-try1` では、取り込みの最初の 5 秒から BadDLLP が約 46,000〜62,000 件/5 秒に増え、約 107 秒後に FCP が起きた
- `2-1-4096-try1` では、FCP の直前まで BadDLLP は 977〜1,133 件/5 秒でふだんどおりだった。**BadDLLP の急増は FCP の前触れとは限らない**
- `s1-30fps-try2`（30 fps）でも、FCP の直前の BadDLLP は 379〜403 件/5 秒で、その回の中央値 498 件より多くなかった
- 補助記録（inv-003 `results/2-1-4096-try1-aux.tsv`、60 秒ごと）: FCP の前の PHY 温度 63.2〜64.2 °C、MAC 58.8〜59.6 °C、TB 20 Gb/s × 2、PCIe のリンクの速さと幅は変化なし

### 再起動の前の `sudo lspci -vvv`（2026-12-18、FCP の後）

写し: inv-003 の `experiments/rx-ring-size/results/2-1-4096-try1-lspci-0601.txt`、`2-1-4096-try1-lspci-0700.txt`。PCIe 4 か所のリンクと AER の累計などの読み取り: 同じフォルダの `2-1-4096-try1-after-fcp-state.txt`。

- `06:01.0`: UESta `FCP+`、First Error Pointer `0d`（FCP）。HeaderLog `40000020 070006ff f0ac9780 7a80787c`。TLP のヘッダとして読むと、要求元 07:00.0（NIC）からホストのメモリへの 128 バイトのメモリ書き込み（DMA）。FCP のときにヘッダログが意味を持つかは PCIe の仕様で確かめていない
- `07:00.0`: `Control: Mem- BusMaster-`、BAR すべて `[disabled]`。UESta `CmpltTO+`・`UnsupReq+`。HeaderLog はホストから NIC のレジスタ（Region 0 の中の 0x66447d90）への書き込みで、FCP の後に無効になった NIC に書こうとした結果と読める（推定）

### 30 fps の回の `sudo lspci -vvv`（2026-12-22、FCP の後）

写し: 本案件の `experiments/reduced-load/results/s1-30fps-try2-lspci-0601.txt`、`s1-30fps-try2-lspci-0700.txt`。`06:01.0` の UESta（FCP のみ）と HeaderLog の先頭 2 語（NIC から上流への 128 バイトのメモリ書き込み）は、2026-12-18 の回と同じ。違いの一覧は `experiments/reduced-load/experiment_log.md`「再起動の前の `sudo lspci -vvv`」。

### 過去のログ（2026-10-06 〜 2026-12-18）

- journal の全起動と `/var/log/kern.log*`、`/var/log/syslog*` に、FCP・Uncorrectable は 2026-12-17 と 2026-12-18 の 2 回だけ。2026-10-06 より前の記録は PC に無い
- BadDLLP は 2026-10 から出ている（カーネル 6.17、in-tree の atlantic）。そのときの受信は 6〜7 台・1920 × 1080・30 fps（約 3.0〜3.5 Gb/s。SynchroCap の録画 `src/synchroCap/captures/20261006-*`、`20261020-*`）、最長 30 分で、FCP は出ていない

## 未確定の点（調査で切り分けること）

FCP が出たのは 2026-12-16 以降だけで、その前と比べて次の 3 つが同時に変わっている。このうち受信の量は、段 (1) で約 4.42 Gb/s に下げても FCP が起きたので、量の多さだけでは説明できない。残りのどれが関わるかは、まだ分けられない。

| 条件 | 2026-10（FCP なし） | 2026-12-16 以降（FCP 3 回） |
|---|---|---|
| カーネル | 6.17.0-35 | 7.0.0-44（2026-12-08 から） |
| atlantic | in-tree | DKMS のパッチ版（bug-010、2026-12-08 14:38 から） |
| 受信の量 | 約 3.0〜3.5 Gb/s | 約 7.37 Gb/s（PCIe で使える帯域 8.0 Gb/s の約 92 %）で 2 回、約 4.42 Gb/s（同 約 55 %）で 1 回 |

同じ時期の変化はほかに次がある（出典: inv-003 の `README.md` の環境の記録）。どちらも PCIe の経路の外だが、受信のされ方を変えうるので記録しておく:

- 2026-12-16: L2SW（NETGEAR M4250-8G2XF-PoE+）のファームウェアを 13.0.4.14 から 13.0.7.7 に更新。旧ファームウェア（13.0.4.14）はバックアップがあり、戻すことはできる（ユーザー、2026-12-18）
- 2026-12-16 15:33: 8 台目のカメラ `41520557` を接続

このほか、起きた回と起きなかった回の違い（50 fps は 7 回中 2 回、30 fps は 2 回中 1 回）も分かっていない。
