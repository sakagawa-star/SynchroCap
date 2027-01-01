#!/bin/bash
# criteria.md 3 章の 4 のコマンドを短く打つためのもの。中身は同じ。
# 起動ログは app-stdout.log。既にあれば app-stdout-2.log、-3 … にする
set -u
E="$(dirname "$(readlink -f "$0")")"
LOG="$E/results/app-stdout.log"
n=2
while [ -e "$LOG" ]; do LOG="$E/results/app-stdout-$n.log"; n=$((n + 1)); done
echo "起動ログ: $LOG"
PYTHONUNBUFFERED=1 bash ~/bin/start_camera_aurora2.sh 2>&1 | python3 "$E/stamp.py" "$LOG"
