#!/bin/bash
# inv-003 補助記録（criteria 外・判定には使わない）。2026-12-18 ユーザー承認。
# 使い方: aux_monitor.sh <出力tsv> [間隔秒=60]   読み取りのみ。Ctrl-C/kill で終了。
out=$1; iv=${2:-60}
hw=$(ls -d /sys/class/net/enp7s0/device/hwmon/hwmon* | head -1)
tb=/sys/bus/thunderbolt/devices/0-1
p() { cat /sys/bus/pci/devices/$1/current_link_speed | tr -d ' '; }
w() { cat /sys/bus/pci/devices/$1/current_link_width; }
[ -s "$out" ] || echo -e "time\tphy_mC\tmac_mC\ttb_rx\ttb_rx_lanes\ttb_tx\ttb_tx_lanes\tpcie_00:07.0\tpcie_06:01.0\tpcie_07:00.0\tbaddllp_06:01.0\tcor_total_06:01.0\tfatal_07:00.0" > "$out"
while :; do
  echo -e "$(date +%F_%T)\t$(cat $hw/temp1_input)\t$(cat $hw/temp2_input)\t$(cat $tb/rx_speed|tr -d ' ')\t$(cat $tb/rx_lanes)\t$(cat $tb/tx_speed|tr -d ' ')\t$(cat $tb/tx_lanes)\t$(p 0000:00:07.0)x$(w 0000:00:07.0)\t$(p 0000:06:01.0)x$(w 0000:06:01.0)\t$(p 0000:07:00.0)x$(w 0000:07:00.0)\t$(awk '/^BadDLLP/{print $2}' /sys/bus/pci/devices/0000:06:01.0/aer_dev_correctable)\t$(awk '/^TOTAL_ERR_COR/{print $2}' /sys/bus/pci/devices/0000:06:01.0/aer_dev_correctable)\t$(awk '/^TOTAL_ERR_FATAL/{print $2}' /sys/bus/pci/devices/0000:07:00.0/aer_dev_fatal)" >> "$out"
  sleep $iv
done
