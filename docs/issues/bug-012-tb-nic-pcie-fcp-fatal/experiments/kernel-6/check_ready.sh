#!/bin/bash
# 各回の前の確認（link-speed criteria 4.3 の項目）。sudo 不要。リポジトリのルートで bash を付けて実行する。
# 使い方: check_ready.sh <期待するリンク速度 8.0|5.0> "<訂正できないエラーを調べ始める時刻>" ["<リンクの変化を調べ始める時刻。省略すると前の引数と同じ>"]
# 起動の直後や RX の設定の直後は、正常でも link change が記録される。初回は 3 番目の引数に、それらが済んだ後の時刻を渡す
case $1 in 8.0|5.0) ;; *) echo "リンク速度は 8.0 か 5.0"; exit 1;; esac
for t in "$2" "${3:-$2}"; do [ -n "$t" ] && date -d "$t" >/dev/null 2>&1 && [ "$(date -d "$t" +%s)" -le "$(date +%s)" ] || { echo "時刻の引数が正しくない: '$t'"; exit 1; }; done
ok=1; ng() { echo "NG: $*"; ok=0; }
date '+%F %T'
for p in 06:01.0 07:00.0; do d=/sys/bus/pci/devices/0000:$p; s=$(cat $d/current_link_speed); w=$(cat $d/current_link_width); echo "$p $s x$w fatal=$(awk '/TOTAL/{print $2}' $d/aer_dev_fatal) nonfatal=$(awk '/TOTAL/{print $2}' $d/aer_dev_nonfatal)"
 [ "${s%% *}" = "$1" ] && [ "$w" = 2 ] || ng "$p リンク"; done
# ログを取れなかったときに「記録なし」と取り違えないよう、取得の成功を先に確かめる
klog() { local o; o=$(journalctl -k --since "$1" --no-pager 2>&1) || { echo "ログを取得できない: $o"; return; }; grep -E "$2" <<< "$o"; }
k=$(klog "$2" 'Uncorrectable|recovery failed'); [ -z "$k" ] || ng "カーネルログ: $k"
k=$(klog "${3:-$2}" 'link change'); [ -z "$k" ] || ng "リンクの変化: $k"
[ "$(ethtool -g enp7s0 | sed -n '/Current/,$p' | awk '/^RX:/{print $2}')" = 4096 ] || ng RX
for i in $(awk -F: '/enp7s0/{print $1}' /proc/interrupts); do [ "$(cat /proc/irq/$i/smp_affinity_list)" = 0-7 ] || ng "IRQ $i"; done
ip -br a show enp7s0 | grep -q 'UP .*10.10.10.101/24' || ng "enp7s0"
for s in ptp4l-gm phc2sys-gm; do systemctl is-active -q $s || ng $s; done
# 機内モード OFF（kernel-6 criteria 2 章）。Wi-Fi の rfkill が見つからないときも不合格にする
n=0; for r in /sys/class/rfkill/rfkill*; do [ "$(cat $r/type 2>/dev/null)" = wlan ] || continue; n=$((n+1)); echo "Wi-Fi rfkill soft=$(cat $r/soft) hard=$(cat $r/hard)"; [ "$(cat $r/soft)$(cat $r/hard)" = 00 ] || ng "機内モードが ON"; done
[ $n -ge 1 ] || ng "Wi-Fi の rfkill が見つからない"
s=$(cat /sys/class/net/wlp129s0/operstate 2>/dev/null); [ -n "$s" ] || ng "wlp129s0 の状態を読めない"; [ "$s" != up ] || ng "Wi-Fi に接続している"
m="$(powerprofilesctl get) $(cat /sys/firmware/acpi/platform_profile)"; echo "電源モード $m"; [ "$m" = "balanced balanced" ] || ng "電源モード"
pgrep -f 'main.py' >/dev/null && ng "SynchroCap が動いている"
journalctl -u phc2sys-gm -n 1 --no-pager
timeout 100 micromamba run -n SynchroCap python docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/ptp_wait.py 2>/dev/null | tail -1 | grep -q 'ALL SLAVE' && echo "8 台とも Slave" || ng "カメラ"
[ $ok = 1 ] && echo 合格 || { echo 不合格; exit 1; }
