#!/bin/bash
# 1 回分の取り込みと記録を行う（criteria.md 4.2）。リポジトリのルートで実行する。sudo 不要。
# 使い方: run_once.sh <識別子> <秒数> <結果のディレクトリ>
id=$1; dur=$2; R=$3; L=docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments/link-speed
[ -n "$id" ] && [ -n "$dur" ] && [ -d "$R" ] || { echo "引数が足りない、または結果のディレクトリがない" >&2; exit 1; }
n=1; while [ -e "$R/$id-try$n.json" ] || [ -e "$R/$id-try$n-aer.tsv" ]; do n=$((n+1)); done
b=$R/$id-try$n; since=$(date '+%F %T')
unc() { cat /sys/bus/pci/devices/0000:0{6:01,7:00}.0/aer_dev_{fatal,nonfatal} 2>/dev/null | awk '/^TOTAL/{s+=$2} END{print s+0}'; }
u0=$(unc); rec=; drp=; cap=
stop_capture() { pkill -INT -f "python tools/inv003_rx_ring_capture.py .*--label $id\$"; }
# 正常終了・中断（Ctrl-C、SIGTERM）・途中の失敗のどれでも、取り込みと記録を止めてカーネルログを保存する
cleanup() {
  trap '' INT TERM
  if [ -n "$cap" ] && kill -0 "$cap" 2>/dev/null; then echo "中断: 取り込みを止める"; stop_capture; wait "$cap"; fi
  for p in $rec $drp; do kill "$p" 2>/dev/null; wait "$p" 2>/dev/null; done
  journalctl -k --since "$since" --no-pager > "$b-kern.log"
}
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
bash $L/record_aer.sh "$b-aer.tsv" 5 & rec=$!
( while :; do echo -e "$(date +%F_%T)\t$(ethtool -S enp7s0 | awk '/InDroppedDma/{print $2}')"; sleep 10; done > "$b-dropped.tsv" ) & drp=$!
sleep 10
if ! kill -0 $rec 2>/dev/null || [ "$(wc -l < "$b-aer.tsv")" -lt 2 ]; then echo "記録が始まらない"; exit 1; fi
micromamba run -n SynchroCap python tools/inv003_rx_ring_capture.py --expect-rx 4096 --fps 30 --duration $dur --out $R --label $id > "$b-stdout.log" 2>&1 & cap=$!
stopped=0
while kill -0 $cap 2>/dev/null; do
  if [ $stopped = 0 ] && [ "$(unc)" -gt "$u0" ]; then
    stopped=1; echo "$(date '+%T') Uncorrectable を検出、SIGINT を送る"
    stop_capture
  fi
  sleep 1
done
wait $cap; rc=$?; cap=
[ $stopped = 1 ] && sleep 10
cleanup; trap - EXIT
echo "$b capture rc=$rc stopped=$stopped uncorrectable増分=$(( $(unc) - u0 ))"
grep -E 'Uncorrectable|recovery failed|link change' "$b-kern.log"
# 結果の JSON は取り込みのスクリプトが番号を付けるので、実際に保存された名前を使う
j=$(sed -n 's/^saved: //p' "$b-stdout.log" | tail -1)
[ -n "$j" ] && [ -f "$j" ] || { echo "結果の JSON がない（$b-stdout.log を見る）"; exit 1; }
[ "$j" = "$b.json" ] || echo "注意: JSON の番号が記録と違う: $j"
python3 $L/count_errors.py "$j" "$b-aer.tsv"; echo "count rc=$?"
python3 - "$j" <<'P'
import json,sys
d=json.load(open(sys.argv[1])); print('t0',d['t0'],'invalid',d['invalid'],'error',repr(d['error']),'missing',d['counters_missing'],'ring',d['ring'])
for c in d['cameras']:
    x=c.get('counters_delta') or {}
    print(c['serial'],'exp',round(c.get('expected_frames') or 0,1),x,'pkt',c.get('packet_size_window_start'),c.get('packet_size_window_end'),'bad',c['unrestored'],c['stop_failed'],c['errors'])
f=d['counters_diff'] or {}
print({k:f.get(k) for k in ('ethtool.InDroppedDma','ethtool.InErrors','ethtool.InPackets','ethtool.InOctets','carrier_changes','softnet.dropped','udp.RcvbufErrors','udp.InErrors')})
P
