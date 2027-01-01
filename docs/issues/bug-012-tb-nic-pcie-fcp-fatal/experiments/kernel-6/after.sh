#!/bin/bash
# 1 回の取り込みの後に、結果のまとめと次の回の前の確認を出す。リポジトリのルートで実行する。sudo 不要。
# 使い方: after.sh <識別子 k6-B-30fps> <回> <run_once.sh の出力ファイル>
E=docs/issues/bug-012-tb-nic-pcie-fcp-fatal/experiments; b=$E/kernel-6/results/$1-try$2
case $1 in k6-*) want=588DA98FFF49F8E0F9D249A;; *) echo "識別子が正しくない"; exit 1;; esac
[ -f "$3" ] && [ -f "$b.json" ] && [ -f "$b-kern.log" ] || { echo "出力ファイルか結果がない: $3 $b"; exit 1; }
cat "$3"
echo "== カーネルログの PCIe エラー"; grep -oE '0000:[0-9a-f:.]+: PCIe Bus Error: severity=[^,]*' "$b-kern.log" | sort | uniq -c
echo "== NIC の温度"; awk -F'\t' 'NR>1{if(!m||$3<m)m=$3; if($3>x)x=$3} END{printf "%.1f〜%.1f\n",m/1000,x/1000}' "$b-aer.tsv"
T0=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['t0'][:19].replace('T',' '))" "$b.json"); echo "T0 $T0"
p=$(journalctl -u phc2sys-gm --since "$T0" --until "$(date -d "$T0 3600 seconds" '+%F %T')" --no-pager)
echo "== phc2sys のずれの上位 3 つ"; awk '{for(i=1;i<NF;i++)if($i=="offset"){a=$(i+1);if(a<0)a=-a;print a,$3}}' <<< "$p" | sort -rn | head -3
echo "clock jumped: $(grep -c 'clock jumped' <<< "$p") 回"
v=$(cat /sys/module/atlantic/srcversion); [ "$v" = $want ] && echo "ドライバ: $v（段階どおり）" || echo "NG: ドライバ $v"
echo "== 取り込みの間の無線・電源"; bash $E/kernel-6/check_after.sh "$T0"; a=$?
echo "== 次の回の前の確認"; bash $E/kernel-6/check_ready.sh 8.0 "$(date -d "$T0 15 seconds ago" '+%F %T')"; r=$?
[ $a = 0 ] && [ $r = 0 ]
