#!/bin/bash
# criteria.md 3.3 の項目を読む（読み取りのみ、sudo 不要）
date '+%F %T %z'; uname -r; uptime -s
echo "## boltctl"; boltctl list
T=/sys/bus/thunderbolt/devices/0-1
echo "## thunderbolt 0-1"; for a in unique_id device_name nvm_version generation rx_speed rx_lanes tx_speed tx_lanes authorized; do echo "$a: $(cat $T/$a 2>&1)"; done
echo "## PCIe"; for p in 00:07.0 05:00.0 06:01.0 07:00.0; do P=/sys/bus/pci/devices/0000:$p; echo "$p $(cat $P/vendor):$(cat $P/device) rev $(cat $P/revision) link $(cat $P/current_link_speed) x$(cat $P/current_link_width)"; done
echo "## NIC"; ethtool -P enp7s0; ethtool -i enp7s0 | head -3; ip addr show enp7s0; ethtool enp7s0 2>/dev/null | grep -E 'Speed|Duplex|Link detected'
echo "srcversion: $(cat /sys/module/atlantic/srcversion)"
echo "## ring"; ethtool -g enp7s0
echo "## IRQ"; for i in $(grep enp7s0 /proc/interrupts | awk '{print $1}' | tr -d :); do echo "$i $(cat /proc/irq/$i/smp_affinity_list)"; done
echo "## services"; systemctl is-active ptp4l-gm phc2sys-gm
echo "## kernel log"; journalctl -k -b 0 --no-pager | grep -E 'Uncorrectable|FCP|recovery failed|enp7s0: atlantic: link change'
echo "## ptp4l-gm"; journalctl -u ptp4l-gm -b 0 --no-pager | grep -E 'MASTER|selected|grand master' | tail -5
