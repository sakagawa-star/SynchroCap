#!/bin/bash
# 録画の間の記録（criteria.md 4.2）。リポジトリのルートで実行する。読み取りのみ、sudo 不要。
# 使い方: monitor.sh <識別子> <最長の秒数>   SIGTERM・Ctrl-C で終了。訂正できないエラーを検出したら 30 秒後に自分で終わる
id=$1; max=$2; D=docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments; R=$D/app-recording/results
[ -n "$id" ] && [ -n "$max" ] && [ -d "$R" ] || { echo "引数が足りない、または結果のディレクトリがない" >&2; exit 1; }
n=1; while [ -e "$R/$id-try$n-aer.tsv" ]; do n=$((n+1)); done
b=$R/$id-try$n; since=$(date '+%F %T'); since_e=$(date -d "$since" +%s); rec=
unc() { cat /sys/bus/pci/devices/0000:0{6:01,7:00}.0/aer_dev_{fatal,nonfatal} 2>/dev/null | awk '/^TOTAL/{s+=$2} END{print s+0}'; }
u0=$(unc)
cleanup() { trap - EXIT; [ -n "$rec" ] && kill "$rec" 2>/dev/null; until_e=$(date +%s.%3N); journalctl -k --since "$since" -o short-unix --no-pager > "$b-kern.log"; echo "rc=$? since=$since_e until=$until_e" > "$b-kern.meta"; echo "終了 $(date +%T) 訂正できないエラーの増分 $(( $(unc) - u0 ))"; }
trap cleanup EXIT; trap 'exit 0' INT TERM
bash $D/link-speed/record_aer.sh "$b-aer.tsv" 5 & rec=$!
echo -e "epoch\tInDroppedDma\tInErrors\tavail_bytes\tdirty_kB\tenc_util\tffmpeg_procs" > "$b-sys.tsv"
echo "開始 $b"; end=$((SECONDS+max)); stop_at=
while [ $SECONDS -lt $end ]; do
  s=$(ethtool -S enp7s0 2>/dev/null | awk '$1=="InDroppedDma:"{d=$2} $1=="InErrors:"{e=$2} END{print d "\t" e}')
  echo -e "$(date +%s.%3N)\t$s\t$(df -B1 --output=avail src/synchroCap/captures | tail -1 | tr -d ' ')\t$(awk '/^Dirty:/{print $2}' /proc/meminfo)\t$(nvidia-smi --query-gpu=utilization.encoder --format=csv,noheader,nounits 2>/dev/null)\t$(pgrep -xc ffmpeg)" >> "$b-sys.tsv"
  if [ -z "$stop_at" ] && [ "$(unc)" -gt "$u0" ]; then echo "$(date +%T) 訂正できないエラーを検出"; stop_at=$((SECONDS+30)); fi
  [ -n "$stop_at" ] && [ $SECONDS -ge $stop_at ] && break
  sleep 5 & wait $!
done
