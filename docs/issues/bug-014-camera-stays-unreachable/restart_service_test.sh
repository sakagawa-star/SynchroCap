#!/bin/bash
# bug-014 の切り分け: カメラの電源には触れず、PC 側の常駐プログラムだけを再起動して、05520125 が「届く」に戻るかを見る
# 使い方（SynchroCap を閉じてから）: sudo bash <このファイル>
set -u
HERE=$(dirname "$(readlink -f "$0")"); R=$HERE/results; S=$(date +%Y%m%d-%H%M%S)
die() { echo "中止: $1" >&2; exit 1; }
[ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ] || die "sudo を付けて実行してください"
pgrep -f 'python main\.py' >/dev/null && die "SynchroCap を閉じてから実行してください"
status() {
    timeout 40 runuser -u "$SUDO_USER" -- env GENICAM_GENTL64_PATH=/usr/lib/x86_64-linux-gnu/gentl/tis \
        /home/digital-twin/micromamba/envs/SynchroCap/bin/python "$HERE/camera_status.py" 2>/dev/null
}
{
    echo "== 再起動の前 $(date +%T)"
    # 05520125（.1）と、比べるための 05520126（.2）の制御用の通信だけを 20 秒記録する
    timeout 20 tcpdump -i enp7s0 -nn -s 300 -U -w - '(host 10.10.10.1 or host 10.10.10.2) and (udp port 3956 or icmp or arp)' > "$R/$S-before.pcap" 2>/dev/null &
    sleep 2; status; wait
    echo "== 常駐プログラムを再起動（最大 約 90 秒）$(date +%T)"
    systemctl restart ic4-gentl-gev.service; echo "終了コード $?"; sleep 5
    echo "== 再起動の後 $(date +%T)"
    systemctl is-active ic4-gentl-gev.service; status
    echo "== 終わり $(date +%T)"
} | tee "$R/$S.txt"
chown "$SUDO_USER:" "$R/$S"*
