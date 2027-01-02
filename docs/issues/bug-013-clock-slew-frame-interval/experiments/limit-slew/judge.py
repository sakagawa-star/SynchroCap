"""bug-013 の試験の判定（criteria.md 4 章）。使い方: python3 judge.py [結果のフォルダ]"""
import glob
import json
import os
import sys

R = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
NOMINAL, MAX_GAP_S, EDGE_S, DURATION_S = 1e9 / 30, 1.0, 1.0, 2100
# 試験が最後まで進んだときの phases.log の行の順序と、区間の最短の長さ（秒）
ORDER = ["waiting", "recording", "settle"] + ["before"] * 4 + ["apply", "update1", "update2", "update3"] + ["after"] * 8 + ["done", "restored"]
MIN_LENGTH = {"before": 60, "after": 150}
LIMIT_US, MIN_MOVE_MS, MIN_BEFORE_PPM, MAX_AFTER_PPM = 100.0, 0.4, 50.0, 8.0
SLEW_PPM, VISIBLE_US = 2.5, 4.0  # ずれを直している最中とみなす速さ、カメラが目に見える直し方をしたとみなすずれ

events = [(float(p[0]), p[1], p[2] if len(p) > 2 else "") for p in (x.split() for x in open(R + "/phases.log"))]
# 区間の終わりは、次の行（次の切り替え、apply、done）の時刻
phases = [(a[0], b[0], a[1], a[2]) for a, b in zip(events, events[1:]) if a[1] in ("before", "after")]
# 時刻、時計、補正の速さの合計、そのうちずれを直す速さ（合計から、chronyc tracking の Frequency が示す平常の補正を除く）
clock = []
for p in (x.split(None, 4) for x in open(R + "/clock.log")):
    total, track = float(p[2]) + (int(p[3]) - 10000) * 100, p[4].split(",") if len(p) > 4 else []
    clock.append((float(p[0]), int(p[1]), total, total + float(track[7]) if len(track) > 7 else 0.0))
cams, missing = {}, 0
for path in sorted(glob.glob(R + "/cam*.csv")):
    rows = [tuple(map(int, x.split(",")[:2])) for x in open(path).read().splitlines()[1:]]
    if not rows:
        print("0 枚:", path)
        continue
    missing += sum(b[0] - a[0] != 1 for a, b in zip(rows, rows[1:]))
    cams[os.path.basename(path)[3:11]] = [(b[1] / 1e9, (b[1] - a[1] - NOMINAL * max(1, b[0] - a[0])) / 1e3) for a, b in zip(rows, rows[1:])]
print("映像のあるカメラ", len(cams), "番号の差が 1 でない所", missing)
# 録画が最後まで進み、映像のある全カメラが録画の始まりから終わりまで（端の誤差 1.0 秒以内）撮れているか
rec = json.load(open(R + "/recording.json")) if os.path.exists(R + "/recording.json") else None
covered = False
if rec and rec["duration_s"] == DURATION_S:
    first, last = rec["start_ns"] / 1e9, rec["start_ns"] / 1e9 + DURATION_S
    covered = all(v and v[0][0] <= first + EDGE_S and v[-1][0] >= last - EDGE_S for v in cams.values())
print("全カメラが録画の終わりまで撮れている:", covered)
out = {"before": [], "after": []}
for t, end, name, offset in phases:
    seg = [c for c in clock if t <= c[0] < end]
    drift = sum(abs(b[1] - a[1]) for a, b in zip(seg, seg[1:]) if abs(a[3]) > SLEW_PPM) / 1e6
    ppm = max((abs(c[2]) for c in seg), default=float("nan"))
    times = [t] + [c[0] for c in seg] + [end]
    gap = max(b - a for a, b in zip(times, times[1:]))
    dev = {s: max((abs(d) for x, d in v if t <= x < end), default=None) for s, v in cams.items()}
    full = end - t >= MIN_LENGTH[name] and gap <= MAX_GAP_S and None not in dev.values() and all(v and v[0][0] <= t and v[-1][0] >= end for v in cams.values())
    worst = max((d for d in dev.values() if d is not None), default=float("nan"))
    out[name].append((drift, ppm, worst, full))
    print(f"{name} offset={offset} 動いた量={drift:.3f}ms 速さ={ppm:.1f}ppm ずれの最大={worst:.1f}us 記録のすき間={gap:.2f}s 記録がそろう={full}")
ok = covered and [e[1] for e in events] == ORDER and len(out["before"]) == 4 and len(out["after"]) == 8 and len(cams) >= 7 and all(x[3] for v in out.values() for x in v)
c1 = ok and sum(d >= MIN_MOVE_MS and p > MIN_BEFORE_PPM for d, p, *_ in out["before"]) >= 3 and max(x[2] for x in out["before"]) > LIMIT_US
c2 = ok and sum(d >= MIN_MOVE_MS and w > VISIBLE_US for d, _, w, _ in out["after"]) >= 4
c3 = ok and all(p <= MAX_AFTER_PPM for _, p, *_ in out["after"])
# 上限を付けて 3 回目の更新が済んでから録画の終わりまでの全体で、ずれの最大を見る
start = next((e[0] for e in events if e[1] == "update3"), None)
whole = max((abs(d) for v in cams.values() for x, d in v if start and x >= start), default=float("nan"))
print(f"上限を付けた後の全体のずれの最大={whole:.1f}us")
c4 = whole <= LIMIT_US
c5 = missing == 0
print("J0 記録:", ok, "J1 修正前に再現:", c1, "J2 修正後も乱れを起こせた:", c2, "J3 速さの上限:", c3, "J4 ずれ 0.1 ms 以内:", c4, "J5 欠けなし:", c5)
print("判定:", "不合格" if whole > LIMIT_US else "判定不能" if not (ok and c1 and c2) else "合格" if c3 and c4 and c5 else "不合格")
