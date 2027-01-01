#!/bin/bash
# criteria.md 4.2 の記録。06:01.0 と 07:00.0 のリンクと AER の累計を一定間隔で書く（読み取りのみ、sudo 不要）
# 使い方: record_aer.sh <出力tsv> [間隔秒=5]   kill で終了。既存のファイルには書かない。
out=$1; iv=${2:-5}
[ -n "$out" ] || { echo "出力ファイルを指定する" >&2; exit 1; }
[ -e "$out" ] && { echo "既にある: $out" >&2; exit 1; }
B=/sys/bus/pci/devices/0000:
hw=$(ls -d /sys/class/net/enp7s0/device/hwmon/hwmon* | head -1)
cor="RxErr BadTLP BadDLLP Rollover Timeout"
h="epoch\ttime\tphy_mC"
for p in 06:01.0 07:00.0; do h+="\tspeed_$p\twidth_$p"; for n in $cor; do h+="\t${n}_$p"; done; h+="\tfatal_$p\tnonfatal_$p"; done
echo -e "$h" > "$out" || { echo "書き込めない: $out" >&2; exit 1; }
while :; do
  r="$(date +%s.%3N)\t$(date +%F_%T)\t$(cat "$hw/temp1_input" 2>/dev/null)"
  for p in 06:01.0 07:00.0; do
    d=$B$p
    r+="\t$(awk '{print $1}' $d/current_link_speed 2>/dev/null)\t$(cat $d/current_link_width 2>/dev/null)"
    r+="$(awk -v L="$cor" '{v[$1]=$2} END{n=split(L,a," "); for(i=1;i<=n;i++) printf "\\t%s", v[a[i]]}' $d/aer_dev_correctable 2>/dev/null)"
    r+="\t$(awk '/^TOTAL_ERR_FATAL/{print $2}' $d/aer_dev_fatal 2>/dev/null)\t$(awk '/^TOTAL_ERR_NONFATAL/{print $2}' $d/aer_dev_nonfatal 2>/dev/null)"
  done
  echo -e "$r" >> "$out" || { echo "書き込めない: $out" >&2; exit 1; }
  sleep "$iv"
done
