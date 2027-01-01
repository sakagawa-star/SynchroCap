#!/usr/bin/env python3
"""標準入力の各行を画面に出し、時刻（epoch 秒）を付けてファイルにも書く。使い方: ... 2>&1 | stamp.py <出力>（既存のファイルには書かない）"""
import sys, time
with open(sys.argv[1], "x", encoding="utf-8") as f:
    for line in iter(sys.stdin.readline, ""):
        f.write(f"{time.time():.3f}\t{line.rstrip(chr(10))}\n"); f.flush()
        sys.stdout.write(line); sys.stdout.flush()
