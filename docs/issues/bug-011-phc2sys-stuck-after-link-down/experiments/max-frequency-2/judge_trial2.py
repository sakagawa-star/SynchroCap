"""criteria.md（max-frequency-2）の 4.3・4.4・4.5 と 5 章の C1 を、1 回の試行のログに当てはめて判定する。

使い方:
  python3 judge_trial2.py <phase A|B> <phc2sys.log> <kernel_link.log> <t1> <t4> <pid1> <inv1> <pid4> <inv4>
  ログは journalctl -o short-precise の出力（年は含まないので、t1 の年を補う）。
  t1, t4 は 'YYYY-MM-DD HH:MM:SS.ffffff'。
  phase A は既定の設定、phase B は案 D の設定（max_frequency 1000000）。

前回の実験の judge_trial.py（../max-frequency/judge_trial.py）から、プロセスの同一性・観測の有効性・
条件の有効性・観測が無効なときの続行の判定・C2 の「復帰」の判定は、同じ処理を引き継いでいる。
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
    phase, p_log, k_log, t1s, t4s, pid1, inv1, pid4, inv4 = sys.argv[1:10]
    if phase not in ("A", "B"):
        sys.exit("phase は A か B")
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
    all_pids = []  # 試行の区間のすべての phc2sys の行の PID（4.3 プロセスの同一性）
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

    res = {"phase": phase}
    # --- 4.3 プロセスの同一性
    same = (bool(pid1) and bool(inv1) and pid1 not in ("0", "") and
            pid1 == pid4 and inv1 == inv4 and all(p == pid1 for p in all_pids))
    res["process_same"] = same

    # --- 4.3 観測の有効性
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

    # --- C1（試行の区間）。フェーズ B だけ判定する。フェーズ A は freq の範囲を記録だけする
    samples_all = [r for r in rows if r[2] == "sample"]
    if samples_all:
        res["freq_range_in_trial"] = (min(r[6] for r in samples_all), max(r[6] for r in samples_all))
    if phase == "B":
        res["C1"] = all(-LIMIT_FREQ <= r[6] <= LIMIT_FREQ for r in samples_all)
    else:
        res["C1"] = "フェーズ A は試行の区間では判定しない（記録だけ）"

    if not (same and obs):
        if same and not obs:
            # 4.3「観測が無効な試行の扱い」: 続行の条件 1（[t4 − 60 秒, t4]）
            c0, c1 = t4.timestamp() - 60, t4.timestamp()
            seg = [r for r in rows if r[2] == "sample" and c0 <= r[0].timestamp() <= c1]
            cont = len(seg) >= 2
            if cont:
                cont = (seg[0][0].timestamp() - c0 <= 2.0 and c1 - seg[-1][0].timestamp() <= 2.0
                        and all(b[1] - a[1] <= 2.0 for a, b in zip(seg, seg[1:]))
                        and all(r[5] == 2 and abs(r[4]) <= 10000 for r in seg))
            res["C2"] = "判定不能（観測が無効）"
            res["continue_after_invalid_observation"] = cont
            res["note"] = ("この試行は無効（結果は判定しない）。continue_after_invalid_observation は"
                           "続行の条件 1（[t4 − 60 秒, t4]）の値。False のとき、フェーズ B は中止。"
                           "フェーズ A は criteria.md 4.3 の復旧（t_r を記録）と続行の条件 2 の確認に進む")
        for k, v in res.items():
            print(f"{k}: {v}")
        return

    # --- 4.4 s0 落ち
    during = [r for r in rows if t_down <= r[0] < t_up]
    F = None
    for i, r in enumerate(during):
        if r[2] == "warn" and r[7] in ("FWD", "BACK"):
            nxt = next((x for x in during[i + 1:] if x[2] == "sample"), None)
            if nxt is not None and nxt[5] == 0:
                F = nxt
                break
    res["s0_drop"] = F is not None
    res["s0_drop_trial"] = bool(F is not None and res["condition_valid"])
    if F is not None:
        res["F"] = F[0].strftime("%H:%M:%S.%f")
        res["F_minus_Tdown_s"] = round((F[0] - t_down).total_seconds(), 3)

    # 予測との照合用: リンク断の間の例外の標本（PHC の進み > 0.5 秒。T_down から 1 秒以内の標本は除く）
    samp_sorted = [r for r in rows if r[2] == "sample"]
    exc = []
    for a, b in zip(samp_sorted, samp_sorted[1:]):
        if not (t_down <= b[0] < t_up):
            continue
        if (b[0] - t_down).total_seconds() <= 1.0:
            continue
        adv = (b[1] - a[1]) + (b[4] - a[4]) / 1e9
        if adv > 0.5:
            exc.append((b[0].strftime("%H:%M:%S.%f"), round((b[0] - t_down).total_seconds(), 2),
                        round(adv, 3), b[5], b[6]))
    res["exception_samples"] = exc

    # --- 4.5 復帰（C2）・止まったまま・どちらでもない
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
    stuck_win = [r for r in post_samples if 30 <= (r[0] - t_up).total_seconds() <= 300]
    if S_found:
        res["result"] = "復帰"
    elif stuck_win and all(r[5] == 0 for r in stuck_win):
        res["result"] = "止まったまま"
    else:
        res["result"] = "どちらでもない"
    res["stuck_window_samples"] = len(stuck_win)
    if S_found:
        res["S"] = S_found[0].strftime("%H:%M:%S.%f")
        res["S_minus_Tup_s"] = round((S_found[0] - t_up).total_seconds(), 3)
    win = [r for r in post_samples if (r[0] - t_up).total_seconds() <= 30]
    res["max_abs_offset_after_Tup_30s_ns"] = max(abs(r[4]) for r in win) if win else None
    res["warn_after_Tup_count"] = sum(1 for r in post if r[2] == "warn")
    res["warn_after_Tup_first5"] = [(r[0].strftime("%H:%M:%S.%f"), r[7]) for r in post if r[2] == "warn"][:5]
    res["states_after_Tup_first10"] = [(r[0].strftime("%H:%M:%S"), r[5], r[4], r[6]) for r in post_samples[:10]]
    if S_found:
        hold = [r for r in post_samples if r[0] >= S_found[0]]
        res["freq_after_S"] = (min(r[6] for r in hold), max(r[6] for r in hold))
    for k, v in res.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
