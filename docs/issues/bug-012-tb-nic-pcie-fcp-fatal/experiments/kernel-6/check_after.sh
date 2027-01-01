#!/bin/bash
# 取り込みが終わった後の、機内モード・Wi-Fi・電源モードの確認（kernel-6 criteria 4.2 の 4）。sudo 不要。読み取りのみ
# 使い方: check_after.sh "<その回の T0>"
# 値やログを読めないときも不合格にする
[ -n "$1" ] && date -d "$1" >/dev/null 2>&1 && [ "$(date -d "$1" +%s)" -le "$(date +%s)" ] || { echo "時刻の引数が正しくない: '$1'"; exit 1; }
ok=1; ng() { echo "NG: $*"; ok=0; }
date '+%F %T'
n=0; for r in /sys/class/rfkill/rfkill*; do [ "$(cat $r/type 2>/dev/null)" = wlan ] || continue; n=$((n+1)); [ "$(cat $r/soft)$(cat $r/hard)" = 00 ] || ng "機内モードが ON"; done
[ $n -ge 1 ] || ng "Wi-Fi の rfkill が見つからない"
s=$(cat /sys/class/net/wlp129s0/operstate 2>/dev/null); [ -n "$s" ] || ng "wlp129s0 の状態を読めない"; [ "$s" != up ] || ng "Wi-Fi に接続している"
m="$(powerprofilesctl get) $(cat /sys/firmware/acpi/platform_profile)"; [ "$m" = "balanced balanced" ] || ng "電源モード $m"
# 起動時に NetworkManager は必ず wlp129s0 を記録する。これが読めなければ、ログを読めない状態とみなす
b=$(journalctl -b -t NetworkManager --no-pager 2>&1) && grep -q 'wlp129s0' <<< "$b" || ng "NetworkManager のログを読めない"
o=$(journalctl -b -t NetworkManager --since "$1" --no-pager 2>&1) || ng "ログを取得できない: $o"
k=$(grep -E 'rfkill: Wi-Fi|device \(wlp129s0\): state change: .* -> (prepare|config|need-auth|ip-config|ip-check|secondaries|activated)' <<< "$o"); [ -z "$k" ] || ng "取り込みの間の無線の変化: $k"
[ $ok = 1 ] && echo 合格 || { echo 不合格; exit 1; }
