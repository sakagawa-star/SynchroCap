#!/bin/bash
# criteria.md の 4 回（A B B A）を続けて行う。使い方（SynchroCap を閉じてから）: sudo bash <このファイル>
set -u
HERE=$(dirname "$(readlink -f "$0")"); R=$HERE/results/$(date +%Y%m%d-%H%M%S); S=ic4-gentl-gev.service; p=
die() { echo "中止: $1" >&2; exit 1; }
[ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ] || die "sudo を付けて実行してください"
pgrep -f 'python main\.py' >/dev/null && die "SynchroCap を閉じてから実行してください"
rx() { ethtool -g enp7s0 | awk '/^RX:/{v=$2} END{print v}'; }
[ "$(rx)" = 4096 ] || die "RX が 4096 ではない（今は $(rx)）"
# 使い方: probe {期限の秒} {モード}。期限を過ぎたら外から止め、3 秒で止まらなければ強制終了する（SDK が戻らない場合のため）。
# exec で置き換えるので、$! は timeout の番号になる。timeout は受けた TERM を python に渡す
probe() { exec timeout --foreground -k 3 "$1" setpriv --reuid="$SUDO_UID" --regid="$SUDO_GID" --init-groups \
    env HOME="$(getent passwd "$SUDO_USER" | cut -d: -f6)" GENICAM_GENTL64_PATH=/usr/lib/x86_64-linux-gnu/gentl/tis \
    /home/digital-twin/micromamba/envs/SynchroCap/bin/python "$HERE/probe.py" "$2" 2>>"$R/stderr.txt"; }
# 500 秒に 5 回までの再起動の制限に当たらないよう、数え直してから再起動する
fresh() { systemctl reset-failed $S 2>/dev/null; systemctl restart $S && (probe 35 wait); }
finish() {
    rc=$?; trap '' INT TERM HUP
    if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then   # 先に読み取りを止め、終わったことを確かめる
        kill "$p"; for _ in $(seq 100); do kill -0 "$p" 2>/dev/null || break; sleep 0.1; done
        kill -9 "$p" 2>/dev/null; wait "$p" 2>/dev/null
    fi
    [ "$(rx)" = 4096 ] || { ethtool -G enp7s0 rx 4096; sleep 10; }
    fresh > "$R/finish.jsonl"; f=$?
    chown -R "$SUDO_USER:" "$R"
    if [ "$(rx)" = 4096 ] && [ $f = 0 ]; then echo "後始末: RX 4096、8 台とも Reachable"
    else echo "警告: 後始末に失敗（RX $(rx)、8 台の確認 $f）。この表示を Claude に知らせてください" >&2; rc=1; fi
    exit $rc
}
mkdir -p "$R"; chown "$SUDO_USER:" "$R"
trap finish EXIT; trap 'echo 中断された >&2; exit 1' INT TERM HUP
n=0
for c in A:2048 B:4096 B:2048 A:4096; do
    n=$((n + 1)); m=${c%%:*}; v=${c##*:}; F=$R/$n-$m-rx$v.jsonl
    echo "$n/4 条件 $m（RX $(rx) → $v）$(date +%T)"
    fresh > "$R/$n-fresh.jsonl" || die "8 台が Reachable にならない"
    probe 90 "$m" > "$F" & p=$!
    for _ in $(seq 100); do grep -q '^READY' "$F" && break; sleep 0.1; done
    grep -q '^READY' "$F" || die "読み取りが始まらない"
    ethtool -G enp7s0 rx "$v" || die "RX を変えられない"
    wait $p || die "読み取りが途中で終わった（$F）"
    p=
    python3 "$HERE/judge.py" --one "$F" || die "この回は無効（$F）"
done
touch "$R/complete"   # judge.py は、これがないフォルダを判定しない
echo "4 回とも終わった。結果: $R"
