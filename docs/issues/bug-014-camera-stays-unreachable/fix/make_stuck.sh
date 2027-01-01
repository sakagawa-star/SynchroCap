#!/bin/bash
# 確認 T2 の準備: 05520125 が「届かない」のまま残った状態をわざと作る（RX は 2048 になる）。約 40 秒
# 使い方（SynchroCap を閉じてから）: sudo bash <このファイル>
set -u
X=$(dirname "$(readlink -f "$0")")/../experiments/trigger; D=$(mktemp -d); F=$D/1-B-rx2048.jsonl; trap 'rm -rf "$D"' EXIT
die() { echo "中止: $1" >&2; exit 1; }
[ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ] || die "sudo を付けて実行してください"
pgrep -f 'python main\.py' >/dev/null && die "SynchroCap を閉じてから実行してください"
[ "$(ethtool -g enp7s0 | awk '/^RX:/{v=$2} END{print v}')" = 4096 ] || die "RX が 4096 ではない"
(exec timeout --foreground -k 3 90 setpriv --reuid="$SUDO_UID" --regid="$SUDO_GID" --init-groups \
    env HOME="$(getent passwd "$SUDO_USER" | cut -d: -f6)" GENICAM_GENTL64_PATH=/usr/lib/x86_64-linux-gnu/gentl/tis \
    /home/digital-twin/micromamba/envs/SynchroCap/bin/python "$X/probe.py" B 2>/dev/null) > "$F" & p=$!
for _ in $(seq 100); do grep -q '^READY' "$F" && break; sleep 0.1; done
grep -q '^READY' "$F" || { kill $p 2>/dev/null; die "読み取りが始まらない（8 台とも「届く」状態で実行してください）"; }
ethtool -G enp7s0 rx 2048 || { kill $p 2>/dev/null; die "RX を変えられない"; }
wait $p || die "読み取りが途中で終わった（RX は 2048）"
# 実験と同じ判定（リンクが戻って 20〜30 秒の間、すべて Unreachable）を使う
python3 "$X/judge.py" --one "$F" || die "条件の外（RX は 2048）"
python3 "$X/judge.py" "$D" | grep -qx ' *残る' || die "05520125 は「届かない」になっていない（RX は 2048）"
echo "できた: 05520125 は「届かない」のまま、RX は 2048"
