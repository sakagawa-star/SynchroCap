"""criteria.md の 3.4・3.5・C1・C2・決定的な試行の定義を、1 回の試行のログに当てはめて判定する。

使い方:
  python3 judge_trial.py <phc2sys.log> <kernel_link.log> <t1> <t4> <pid1> <inv1> <pid4> <inv4>
  ログは journalctl -o short-precise の出力（年は含まないので、t1 の年を補う）。
  t1, t4 は 'YYYY-MM-DD HH:MM:SS.ffffff'。
"""
import re
import sys
from datetime import datetime

LIMIT_FREQ = 1000000


def parse_time(line: str, year: int) -> datetime:
    # 例: "12月 10 16:42:58.377535 aurora2 ..."
    m = re.match(r"(\d+)月 (\d+) (\d\d:\d\d:\d\d\.\d+)", line)
    return datetime.strptime(f"{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d} {m.group(3)}",
                             "%Y-%m-%d %H:%M:%S.%f")


def main() -> None:
    p_log, k_log, t1s, t4s, pid1, inv1, pid4, inv4 = sys.argv[1:9]
    t1 = datetime.strptime(t1s, "%Y-%m-%d %H:%M:%S.%f")
    t4 = datetime.strptime(t4s, "%Y-%m-%d %H:%M:%S.%f")
    year = t1.year

    # --- リンクの変化（試行の区間 [t1, t4]）
    links = []
    for line in open(k_log):
        if "enp7s0: atlantic: link change" not in line:
            continue
        t = parse_time(line, year)
        if t1 <= t <= t4:
            kind = "down" if "old 10000 new 0" in line else ("up" if "old 0 new 10000" in line else "other")
            links.append((t, kind))

    # --- phc2sys の行（試行の区間 [t1, t4]）
    rows = []  # (time, mono, kind, pid, offset, state, freq, text)
    all_pids = []  # 試行の区間のすべての phc2sys の行の PID（3.5）
    for line in open(p_log):
        pm = re.search(r" phc2sys\[(\d+)\]:", line)
        if not pm:
            continue
        t = parse_time(line, year)
        if not (t1 <= t <= t4):
            continue
        all_pids.append(pm.group(1))
        m = re.search(r"phc2sys\[(\d+)\]: \[([\d.]+)\] (.*)", line)
        if not m:
            continue
        pid, mono, body = m.group(1), float(m.group(2)), m.group(3)
        if body.startswith("clockcheck"):
            if "forward" in body:
                w = "FWD"
            elif "backward" in body:
                w = "BACK"
            else:
                w = "FREQ"
            rows.append((t, mono, "warn", pid, None, None, None, w))
            continue
        mm = re.search(r"offset\s+(-?\d+) s(\d) freq\s+([+-]\d+)", body)
        if mm:
            rows.append((t, mono, "sample", pid, int(mm.group(1)), int(mm.group(2)), int(mm.group(3)), ""))

    res = {}
    # --- 3.5 プロセスの同一性
    same = (bool(pid1) and bool(inv1) and pid1 not in ("0", "") and
            pid1 == pid4 and inv1 == inv4 and all(p == pid1 for p in all_pids))
    res["process_same"] = same

    # --- 3.4 観測の有効性
    kinds = [k for _, k in links]
    obs = kinds == ["down", "up"]
    t_down = t_up = None
    outage = None
    if obs:
        t_down, t_up = links[0][0], links[1][0]
        outage = (t_up - t_down).total_seconds()
        res["outage_s"] = round(outage, 3)  # 表示用。判定には outage（丸めない値）を使う
        w0 = t_down.timestamp() - 120
        w1 = t_up.timestamp() + 420
        obs = obs and outage <= 300 and w0 >= t1.timestamp() and w1 <= t4.timestamp()
        samp = [r for r in rows if r[2] == "sample" and w0 <= r[0].timestamp() <= w1]
        if len(samp) < 2:
            obs = False
        else:
            if samp[0][0].timestamp() - w0 > 2.0 or w1 - samp[-1][0].timestamp() > 2.0:
                obs = False
            gaps = [b[1] - a[1] for a, b in zip(samp, samp[1:])]
            res["max_gap_s"] = round(max(gaps), 3)
            if max(gaps) > 2.0:
                obs = False
    res["links"] = [(t.strftime("%H:%M:%S.%f"), k) for t, k in links]
    res["observation_valid"] = obs
    res["condition_valid"] = bool(obs and 50 <= outage <= 120)

    # --- C1（試行の区間）
    samples_all = [r for r in rows if r[2] == "sample"]
    res["C1"] = all(-LIMIT_FREQ <= r[6] <= LIMIT_FREQ for r in samples_all)

    if not (same and obs):
        if same and not obs:
            # 3.4「観測が無効な試行の扱い」: [t4 − 60 秒, t4] の続行の条件
            c0, c1 = t4.timestamp() - 60, t4.timestamp()
            seg = [r for r in rows if r[2] == "sample" and c0 <= r[0].timestamp() <= c1]
            cont = len(seg) >= 2
            if cont:
                cont = (seg[0][0].timestamp() - c0 <= 2.0 and c1 - seg[-1][0].timestamp() <= 2.0
                        and all(b[1] - a[1] <= 2.0 for a, b in zip(seg, seg[1:]))
                        and all(r[5] == 2 and abs(r[4]) <= 10000 for r in seg))
            res["C2"] = "判定不能（観測が無効）"
            res["continue_after_invalid_observation"] = cont
        for k, v in res.items():
            print(f"{k}: {v}")
        return

    # --- 決定的な試行
    during = [r for r in rows if t_down <= r[0] < t_up]
    F_idx = None
    for i, r in enumerate(during):
        if r[2] == "warn" and r[7] in ("FWD", "BACK"):
            nxt = next((x for x in during[i + 1:] if x[2] == "sample"), None)
            if nxt is not None and nxt[5] == 0:
                F_idx = during.index(nxt)
                break
    decisive = False
    if F_idx is not None:
        F = during[F_idx]
        before_s2 = [r for r in during[:F_idx] if r[2] == "sample" and r[5] == 2]
        cond2 = bool(before_s2) and before_s2[-1][6] == -LIMIT_FREQ
        after = [r for r in during[F_idx:] if r[2] == "sample"]
        cond3 = all(r[5] == 0 for r in after)
        res["F"] = F[0].strftime("%H:%M:%S.%f")
        res["decisive_cond2"] = cond2
        res["decisive_cond3"] = cond3
        res["decisive_cond3_violations"] = [(r[0].strftime("%H:%M:%S"), r[5], r[6]) for r in after if r[5] != 0]
        decisive = cond2 and cond3
    res["decisive"] = bool(decisive and res["condition_valid"])

    # --- C2
    post = [r for r in rows if r[0] >= t_up]
    post_samples = [r for r in post if r[2] == "sample"]
    S_found = None
    for s in post_samples:
        if (s[0] - t_up).total_seconds() > 30:
            break
        E = next((x for x in post_samples if x[1] >= s[1] + 300), None)
        if E is None:
            continue
        seg = [x for x in post if s[0] <= x[0] <= E[0]]
        segs = [x for x in seg if x[2] == "sample"]
        ok = all(x[5] == 2 and abs(x[4]) <= 10000 for x in segs)
        ok = ok and all(b[1] - a[1] <= 2.0 for a, b in zip(segs, segs[1:]))
        ok = ok and not any(x[2] == "warn" for x in seg)
        if ok:
            S_found = s
            break
    res["C2"] = "recovered" if S_found else "stuck"
    if S_found:
        res["S"] = S_found[0].strftime("%H:%M:%S.%f")
        res["S_minus_Tup_s"] = round((S_found[0] - t_up).total_seconds(), 3)
    win = [r for r in post_samples if (r[0] - t_up).total_seconds() <= 30]
    res["max_abs_offset_after_Tup_30s_ns"] = max(abs(r[4]) for r in win) if win else None
    res["warn_after_Tup"] = [(r[0].strftime("%H:%M:%S.%f"), r[7]) for r in post if r[2] == "warn"]
    res["states_after_Tup_first10"] = [(r[0].strftime("%H:%M:%S"), r[5], r[4], r[6]) for r in post_samples[:10]]
    if S_found:
        hold = [r for r in post_samples if r[0] >= S_found[0]]
        res["freq_after_S"] = (min(r[6] for r in hold), max(r[6] for r in hold))
    for k, v in res.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
