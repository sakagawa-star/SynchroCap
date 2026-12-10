# bug-010: PTP グランドマスター NIC（AQC107 / atlantic）の PHC が約 4.29 秒飛んで戻る

- **Status**: On Hold（bug-011 を先に対応する。2026-12-09）
- **Type**: Bug
- **作成日**: 2026-12-08
- **関連要求**: `docs/requirements.md` §2.1 PTP 構成（PC が PTP グランドマスター）

## 概要

開発機（aurora2）で PTP グランドマスターに使っている 10GbE NIC の PHC（PTP ハードウェアクロック）が、
+2³² ns（4294967296 ns、約 4.29 秒）先に飛び、1〜2 秒後に元へ戻る現象が繰り返し起きる。
PHC はカメラ（PTP Slave）の時刻の基準なので、ジャンプ中はカメラ側の時刻もずれ、
Action Scheduler による同時開始の前提（§2.1）が崩れる。

### 環境

| 項目 | 値 |
|------|-----|
| PC | Alienware 16X Aurora（ノートPC） |
| NIC | StarTech TB310G2（Thunderbolt 接続 10GbE、チップは Marvell/Aquantia AQC107） |
| インターフェース | enp7s0 |
| ドライバ | atlantic（in-tree、`ethtool -i` の version: 7.0.0-44-generic） |
| NIC ファームウェア | 3.1.121 |
| カーネル | 7.0.0-44.44~24.04.1（7.0.14 ベース）。カーネル 6.17 でも発生していた |
| PTP 構成 | `ptp4l-gm.service`（`ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`）、`phc2sys-gm.service`（`phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`） |
| カメラ | DFK 33GR0234（GigE）× 8 |

## 再現手順

1. `ptp4l-gm.service` と `phc2sys-gm.service` を起動する（PC の起動時に自動起動する設定）
2. phc2sys が PHC をシステム時計に周波数調整で追従させている状態で、数十分そのまま待つ
3. phc2sys のログを確認する:

   ```bash
   journalctl -b -u phc2sys-gm --no-pager | grep -A3 "jumped forward"
   ```

4. 次のように、オフセットが 2³² ns 前後に跳ね、1〜2 秒後に戻る:

   ```
   12月 08 13:29:28 aurora2 phc2sys[2513]: [11606.697] enp7s0 sys offset       -29 s2 freq  +53449 delay  15739
   12月 08 13:29:29 aurora2 phc2sys[2513]: [11607.697] clockcheck: clock jumped forward or running faster than expected!
   12月 08 13:29:29 aurora2 phc2sys[2513]: [11607.697] enp7s0 sys offset 4294967319 s0 freq  +53449 delay  15556
   12月 08 13:29:30 aurora2 phc2sys[2513]: [11608.711] enp7s0 sys offset 4294967264 s2 freq  +53414 delay  15732
   12月 08 13:29:31 aurora2 phc2sys[2513]: [11609.712] clockcheck: clock jumped backward or running slower than expected!
   ```

## 観測結果（2026-12-08）

- 現在のブート（10:16 起動）から 13:29 までに "clock jumped forward" が 37 回（約 5 分に 1 回）
- ジャンプの間隔は約 55 秒の整数倍
- ずれの量は毎回 2³² ns 前後

## 原因（調査済みの要点）

- 既知の不具合として報告されている: netdev 2024-07「net: atlantic: PHC time jumps ~4 seconds there and back on AQC107」。
  PTP を有効にし、PHC を周波数調整（ADJ_FREQUENCY）で動かしたときだけ起きる。負の `mac_adj` を 0 に切り詰めると止まることを報告者が確認し、Marvell も当面の策として認めた。上流（v7.0 時点）は未修正
- 原因箇所: `drivers/net/ethernet/aquantia/atlantic/hw_atl/hw_atl_b0.c` の `hw_atl_b0_mac_adj_param_calc()`。
  s64 で計算した補正量を `struct hw_fw_request_ptp_adj_freq`（`hw_atl_utils.h`）の `u32 mac_ns_adj` / `u32 mac_fns_adj` に入れてファームウェアへ渡しているため、
  負の値（例: −1 ns）が 4294967295 ns として扱われる
- この補正は MCP カウンタ（32 ビット、78.125 MHz）が一周する約 55 秒ごとにかかり、観測した周期・ずれの量と一致する
- 2019 年の PTP 対応当初からあるコードで、カーネル 7 で入った不具合ではない

詳細な原因分析は `investigation.md` に記録する。

## 対策の方針（ユーザー決定済み）

- `hw_atl_b0_mac_adj_param_calc()` で負の `mac_ns_adj` / `mac_fns_adj` を 0 に切り詰めるパッチを当てた atlantic ドライバを DKMS でビルドし、in-tree ドライバと入れ替える
- カーネルを 7.0.0-44-generic に固定する（`apt-mark hold`）。修正版ドライバは同じカーネルでしか読み込めず、新カーネルごとの自動ビルドは失敗しうるため。カーネルのセキュリティ更新が止まることは了承済み。固定が外れたときはログイン時の自己チェックが通知する
- この切り詰めは負の補正を捨てる応急処置であり、厳密な修正ではない。捨てた補正による誤差の大きさと、phc2sys で吸収できることを investigation.md で確認する
- 不採用: NIC の交換（ノートPCで 10GbE が必須のため非現実的）、phc2sys を止めて `phc_ctl set` の一度きりにする案（ユーザー却下）、内蔵 Realtek（enp130s0、PHC が無い）

## 調査・修正計画

`investigation.md` を参照。
