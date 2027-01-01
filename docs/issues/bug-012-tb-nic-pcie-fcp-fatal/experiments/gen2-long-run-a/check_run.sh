#!/bin/bash
# 使い方: post.sh <try番号> <タスク出力>。結果の要約と次の回の開始前の確認（読み取りのみ）
R=docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/gen2-long-run-a/results
grep -vE '増分 0  換算件数 0$|: 増分 0$' "$2"
awk -F'\t' 'NR>1{if(!m||$3<m)m=$3;if($3>x)x=$3}END{print "phy",m,x}' $R/g2-A-30fps-try$1-aer.tsv
echo "## 開始前"; date
for p in 06:01.0 07:00.0; do echo $p $(cat /sys/bus/pci/devices/0000:$p/current_link_{speed,width}) $(cat /sys/bus/pci/devices/0000:$p/aer_dev_{correctable,fatal,nonfatal} | grep TOTAL); done
ethtool -g enp7s0 | grep ^RX:; for i in $(awk -F: '/enp7s0/{print $1}' /proc/interrupts); do cat /proc/irq/$i/smp_affinity_list; done | sort | uniq -c
systemctl is-active ptp4l-gm phc2sys-gm; rfkill list wifi | grep Soft; powerprofilesctl get; cat /sys/class/power_supply/A*/online; grep End-Date /var/log/apt/history.log | tail -1
journalctl -k -b 0 --since '16:44:15' --no-pager | grep -E 'Uncorrectable|recovery failed|link change'
pgrep -af 'python.*main.py|inv003_rx'
timeout 100 micromamba run -n SynchroCap python docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/ptp_wait.py 2>/dev/null | grep -E '=|ALL' | tail -2
