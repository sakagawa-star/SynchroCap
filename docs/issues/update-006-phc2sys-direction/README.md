# update-006-phc2sys-direction

## 概要

PTP 環境構築手順にある phc2sys の同期の向きが、実際に運用している開発機（aurora2）の構成と逆になっている。ドキュメントを実運用の構成（システム時計 → NIC の PHC）に合わせる案件。

- **反映先**: `README.md`（ルート）、`dev/tutorials/08_multi_cam_parallel/Readme.md`、`docs/TECH_STACK.md`
- **ステータス**: Closed（2026-12-08）
- **種別**: Update（運用ドキュメントの改訂。コード変更なし）
- **起票日**: 2026-12-08
- **起票のきっかけ**: 2026-12-08 に、ドキュメントと開発機の環境の整合性をチェックした際に発見した

## 調査結果

### 開発機の実構成（2026-12-08 確認）

- 時刻同期: `systemd-timesyncd` が稼働し、`ntp.nict.jp` と同期している（`timedatectl`: `NTP=yes`, `NTPSynchronized=yes`）。chrony / ntpd は動いていない
- phc2sys: systemd サービス `/etc/systemd/system/phc2sys-gm.service`
  - `ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`
  - 向き: システム時計（CLOCK_REALTIME）→ NIC の PHC
- ptp4l: systemd サービス `/etc/systemd/system/ptp4l-gm.service`（`/usr/sbin/ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`）。設定ファイルに `clockClass 6` がある
- 時刻の流れ: NTP → システム時計 →（phc2sys）→ NIC の PHC →（ptp4l）→ カメラ

### ドキュメントの記述（逆向き: NIC の PHC → システム時計）

| ファイル | 行 | 記述 |
|---|---|---|
| `README.md` | 74 | `sudo phc2sys -s enp3s0 -c CLOCK_REALTIME -O 0 -w`（見出し「PHCとシステムクロックを同期」） |
| `dev/tutorials/08_multi_cam_parallel/Readme.md` | 452 | 見出し「Terminal 2 — **sync PHC → system clock** (recommended; keep system time aligned with NIC PHC):」 |
| `dev/tutorials/08_multi_cam_parallel/Readme.md` | 455 | `sudo phc2sys -s enp3s0 -c CLOCK_REALTIME -O 0 -w`（Quick test） |
| `dev/tutorials/08_multi_cam_parallel/Readme.md` | 532 | systemd ユニット例の `ExecStart=/usr/sbin/phc2sys -s enp3s0 -c CLOCK_REALTIME -O 0 -w` |
| `dev/tutorials/08_multi_cam_parallel/Readme.md` | 570 | トラブルシュートで「`phc2sys` (PHC→System as shown)」と向きを明記 |
| `docs/TECH_STACK.md` | 48 | 用途が「PHC-SystemClock 同期」で、向きが書かれていない |

### 実構成の向き（システム時計 → PHC）を正とする理由

- PC は NTP で時刻同期している。ドキュメントの向き（PHC → システム時計）にすると、システム時計を NTP と phc2sys の2つが同時に制御して競合する
- ドキュメントの向きでは PHC が外部の基準を持たずに自走し、少しずつずれていく。システム時計とカメラの時刻もそれに引きずられて、正しい時刻から離れていく
- 実構成の向きなら、時刻の基準は NTP の1つになる。カメラの時刻も正しい日本時刻（UTC）に揃うので、録画のタイムスタンプを他の記録と照合しやすい。ptp4l の `clockClass 6`（外部の基準に追従している Grandmaster という宣言）とも合っている
- PHC → システム時計の向きが適しているのは、PHC が GPS などの外部基準で合わされている場合や、PC が NTP を使わない場合。本プロジェクトの運用はどちらでもない

### 注意点（ドキュメントに書き添える候補）

- timesyncd は、ずれが大きいと時計を一気に飛ばして合わせることがある（ずれが 0.4 秒を超える場合など）。その変化は phc2sys を通してカメラにも伝わるため、録画中に起きるとフレームのタイムスタンプが飛ぶ可能性がある
- 普段は少しずつ補正する。2026-12-08 時点で、直近のずれは −26.7 ms だった

## 取り込み範囲の判断

- 上記の表の6箇所を、システム時計 → PHC の向き（`phc2sys -s CLOCK_REALTIME -c <NIC> -O 0 -w`）に直す。「PC が NTP で時刻同期している前提」であることを書き添える
- 適用範囲は「NTP で時刻同期した PC が PTP Grandmaster になる構成」に限る（codex-01 の指摘で追加）。PC が外部 GM の Slave になる構成では ptp4l が PHC を制御するため、phc2sys は逆向き（PHC → システム時計）にして NTP を止める必要がある。チュートリアルの Goal にこの違いを注記し、systemd ユニット例とトラブルシュートにも適用条件を明記する
- NIC 名の例（`enp3s0`）は例示として残す。開発機の `enp7s0` に置き換えない
- 以下も 2026-12-08 の整合性チェックで見つかったが、本案件のスコープ外とする。必要になったら別案件で扱う
  - ptp4l の設定値の差異（通信方式 `-2`（L2）と UDPv4、`logSyncInterval`、`priority1`、`serverOnly`、設定ファイルのパス）
  - `docs/TECH_STACK.md` の OpenCV 記述（contrib 版が必須と書いているが、実環境は `opencv-python` 4.13 で ArUco が使える）
  - IC4 のバージョン固定値（`environment.yml`）と実環境の差異
  - `setup_env.sh` / `requirements.txt`（コード扱い。update 案件では変更できない）
