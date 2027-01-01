#!/bin/bash
# bug-012 の修正: NIC の PCIe リンクを、つながるたびに自動で Gen2 に下げる udev のルールを入れる
# 使い方（SynchroCap を閉じてから）: sudo bash <このファイル>
set -u
HERE=$(dirname "$(readlink -f "$0")")
RULE=90-synchrocap-nic-gen2.rules
DST=/etc/udev/rules.d/$RULE
PORT=/sys/bus/pci/devices/0000:06:01.0
NICDEV=/sys/bus/pci/devices/0000:07:00.0
die() { echo "中止: $1" >&2; exit 1; }
speeds() { echo "$(cat $PORT/current_link_speed) x$(cat $PORT/current_link_width) / $(cat $NICDEV/current_link_speed) x$(cat $NICDEV/current_link_width)"; }
both() { [ "$(cat $PORT/current_link_speed)" = "$1" ] && [ "$(cat $NICDEV/current_link_speed)" = "$1" ]; }

[ "$(id -u)" = 0 ] || die "sudo を付けて実行してください"
pgrep -f 'python main\.py' >/dev/null && die "SynchroCap を閉じてから実行してください"
[ "$(basename "$(readlink -f /sys/class/net/enp7s0/device)")" = 0000:07:00.0 ] || die "enp7s0 が 0000:07:00.0 ではない"
T=$(grep -lx 'PCIe_Port_Link_Speed_0000:06:01.0' /sys/class/thermal/cooling_device*/type) || die "リンク速度の制御が見つからない"
C=$(dirname "$T")
[ "$(cat "$C/max_state")" = 2 ] || die "max_state が 2 ではない（値の意味が違う）"
if [ -e "$DST" ] && ! cmp -s "$HERE/$RULE" "$DST"; then die "$DST に別の内容のファイルがある"; fi
echo "実行前: $(speeds)"

install -m 644 "$HERE/$RULE" "$DST" || die "ルールを置けない"
udevadm verify "$DST" || { rm "$DST"; die "ルールの文法の誤り（ルールは消した）"; }
udevadm control --reload || die "udev の読み直しに失敗"

# 途中で終わっても（Ctrl+C を含む）、Gen3 のまま残さない。戻せたかは実際の速さで確かめる
restore() {
    trap '' INT TERM HUP
    for n in 1 2 3; do
        both '5.0 GT/s PCIe' && break
        echo 1 > "$C/cur_state"; sleep 1
    done
    both '5.0 GT/s PCIe' && { echo "終了時の速さ: $(speeds)（Gen2）"; return; }
    echo "警告: Gen2 に戻せていない（今は $(speeds)）。このままカメラの受信や録画をしないでください" >&2
    exit 1
}
trap restore EXIT
trap 'echo "中断された" >&2; exit 1' INT TERM HUP

# ルールが働くことを確かめる: いったん Gen3 に戻し、「つながった」という通知だけを起こす
echo 0 > "$C/cur_state"; sleep 1
echo "Gen3 に戻した: $(speeds)"
both '8.0 GT/s PCIe' || die "Gen3 に戻らず、ルールを試験できない"
udevadm trigger --action=add "$C"; udevadm settle --timeout=10; sleep 1
echo "ルールの後: $(speeds)"
both '5.0 GT/s PCIe' || die "ルールで Gen2 にならない"
echo "合格: ルールで Gen2 になった"
