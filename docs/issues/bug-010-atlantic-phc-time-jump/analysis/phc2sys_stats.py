"""bug-010 調査・確認用: phc2sys のログから PHC ジャンプと同期オフセットを集計する。

入力: journalctl -u phc2sys-gm の出力（.gz も可）。連続性の判定にプロセス ID と systemd の行を使うため
  -o short-iso で取得すること（-o cat では連続性が NG になる）
  例: journalctl -b -u phc2sys-gm --no-pager -o short-iso > phc2sys.log

集計の定義:
  - ジャンプ回数: "clockcheck: clock jumped forward" の行数
  - 大オフセット標本: |sys offset| >= 1 s の標本数（状態 s0/s1/s2 を問わない）
  - 定常標本: 状態 s2 で、最初の標本から WARMUP 秒以降、かつ "clock jumped" の行から
    前後 EXCLUDE 秒以内でない標本。|sys offset| の p50 / p95 / p99 / 最大を出す
  - 連続性（bug-010 イテレーション2、codex-04 指摘4。すべて満たせば OK）:
      (a) 標本を出した phc2sys のプロセス ID が 1 つだけ
      (b) 最初の標本より後に phc2sys-gm.service の Started / Stopped / Deactivated / Failed の行が無い
      (c) 連続する標本の時刻差の最大が MAX_GAP 秒以下（既定 5 秒。ベースラインは 1.03 秒）
      (d) 標本数 / 期間 [秒] が MIN_RATIO 以上（既定 0.95。ベースラインは 0.986）
      (e) 期間が MIN_SPAN 秒以上（既定 21600 秒 = 6 時間。ベースラインの集計では --min-span 0 を指定する）
  - 定常標本の充足（codex-05 指摘4）: 定常標本数 / (期間 - WARMUP) [秒] が MIN_STEADY_RATIO 以上（既定 0.90）。
    s2 以外の標本やジャンプ前後の除外が多いと満たさない（ベースラインはジャンプ前後の除外が多く 0.797）
  - C1・C2 の判定可能性: 連続性と定常標本の充足がともに OK なら「可」。どちらかが NG、または標本が無いときは「不可」
  - C1 違反の観測（codex-06 指摘）: ジャンプ回数（forward）と |offset| >= 1 s の標本数を、判定可能性より先に必ず出す。
    どちらかが 1 以上なら「C1 違反を観測: あり」。判定可能性によらず C1 は不合格（phc2sys の起動直後の
    オフセットは 0.5 ms 程度で、1 s 以上になるのはジャンプのときだけ。ベースラインと直近 4 回の起動で確認）
  - 終了コード: 判定可能なら 0、判定不能なら 2（標本が無いときも 2）
  - 予測: 定常標本の freq [ppb] を adj_model に入れ、mac_ns_adj < 0 となる標本の割合と、
    そこから見込まれる平均ジャンプ間隔（MCP 一周 54.976 秒 / 割合）を出す

使い方:
  python3 -I phc2sys_stats.py LOG [--warmup 300] [--exclude 30]
                                  [--max-gap 5] [--min-ratio 0.95] [--min-span 21600] [--min-steady-ratio 0.90]
"""

import argparse
import gzip
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adj_model import mac_adj  # noqa: E402

MCP_PERIOD_S = (1 << 32) / (312_500_000 / 4)  # 54.976 秒

RX_OFF = re.compile(r"\[([\d.]+)\] \S+ sys offset\s+(-?\d+) s(\d) freq\s+([+-]?\d+)")
RX_JUMP = re.compile(r"\[([\d.]+)\] clockcheck: clock jumped (forward|backward)")
RX_PID = re.compile(r"phc2sys\[(\d+)\]: \[[\d.]+\] \S+ sys offset")
RX_UNIT = re.compile(r"systemd\[1\]: (Started|Stopped|Stopping|Starting|Deactivated|Failed|phc2sys-gm\.service: )")


def pct(sorted_vals: list[int], q: float) -> int:
    return sorted_vals[min(len(sorted_vals) - 1, int(len(sorted_vals) * q))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--warmup", type=float, default=300.0)
    ap.add_argument("--exclude", type=float, default=30.0)
    ap.add_argument("--max-gap", type=float, default=5.0)
    ap.add_argument("--min-ratio", type=float, default=0.95)
    ap.add_argument("--min-span", type=float, default=21600.0)
    ap.add_argument("--min-steady-ratio", type=float, default=0.90)
    a = ap.parse_args()

    opener = gzip.open if a.log.endswith(".gz") else open
    with opener(a.log, "rt") as f:
        lines = f.read().splitlines()

    rows = [(float(m[1]), int(m[2]), int(m[3]), int(m[4])) for l in lines if (m := RX_OFF.search(l))]
    jumps = [(float(m[1]), m[2]) for l in lines if (m := RX_JUMP.search(l))]
    fwd = [t for t, d in jumps if d == "forward"]
    jt = [t for t, _ in jumps]
    big = sum(1 for r in rows if abs(r[1]) >= 10**9)
    print(f"ジャンプ回数 (forward): {len(fwd)}")
    print(f"|offset| >= 1 s の標本数: {big}")
    print(f"C1 違反を観測: {'あり' if fwd or big else 'なし'}")
    if not rows:
        print("phc2sys の標本が無い")
        print("C1・C2 の判定可能性: 不可")
        sys.exit(2)
    t0, t1 = rows[0][0], rows[-1][0]
    span = t1 - t0

    print(f"標本数: {len(rows)}  期間: {span:.0f} 秒 ({span / 3600:.2f} 時間)")

    # 連続性
    pids = {m[1] for l in lines if (m := RX_PID.search(l))}
    first_idx = next(i for i, l in enumerate(lines) if RX_OFF.search(l))
    unit_after = [l for l in lines[first_idx + 1:] if RX_UNIT.search(l)]
    times = [r[0] for r in rows]
    max_gap = max((b - c for c, b in zip(times, times[1:])), default=float("inf"))
    ratio = len(rows) / span if span > 0 else 0.0
    checks = [
        ("(a) プロセス ID が 1 つ", len(pids) == 1, f"{sorted(pids) if pids else '取得できない'}"),
        ("(b) 最初の標本後に unit の起動・停止の行が無い", not unit_after, f"{len(unit_after)} 行"),
        (f"(c) 標本間隔の最大 <= {a.max_gap} 秒", max_gap <= a.max_gap, f"{max_gap:.3f} 秒"),
        (f"(d) 標本数 / 期間 >= {a.min_ratio}", ratio >= a.min_ratio, f"{ratio:.3f}"),
        (f"(e) 期間 >= {a.min_span:.0f} 秒", span >= a.min_span, f"{span:.0f} 秒"),
    ]
    for name, ok, val in checks:
        print(f"連続性 {name}: {'OK' if ok else 'NG'}（{val}）")
    continuity_ok = all(ok for _, ok, _ in checks)
    print(f"連続性: {'OK' if continuity_ok else 'NG'}")
    if fwd:
        print(f"ジャンプの平均間隔: {span / len(fwd):.0f} 秒")
    if len(fwd) >= 2:
        iv = [(b - c) / MCP_PERIOD_S for c, b in zip(fwd, fwd[1:])]
        print("ジャンプ間隔 / MCP 一周: " + ", ".join(f"{x:.2f}" for x in iv))
    steady = [r for r in rows
              if r[2] == 2 and r[0] - t0 >= a.warmup and all(abs(r[0] - j) > a.exclude for j in jt)]
    denom = span - a.warmup
    steady_ratio = len(steady) / denom if denom > 0 else 0.0
    steady_ok = steady_ratio >= a.min_steady_ratio
    print(f"定常標本の充足: {'OK' if steady_ok else 'NG'}（定常標本 {len(steady)} / (期間 - WARMUP) "
          f"{max(denom, 0):.0f} 秒 = {steady_ratio:.3f}、基準 {a.min_steady_ratio}）")
    judgeable = continuity_ok and steady_ok
    print(f"C1・C2 の判定可能性: {'可' if judgeable else '不可'}")
    if not steady:
        print("定常標本なし")
        sys.exit(0 if judgeable else 2)
    off = sorted(abs(r[1]) for r in steady)
    print(f"定常標本: {len(off)}  |offset| [ns] p50={pct(off, .50)} p95={pct(off, .95)} "
          f"p99={pct(off, .99)} max={off[-1]}")
    fr = [r[3] for r in steady]
    print(f"定常 freq [ppb]: min={min(fr)} max={max(fr)}")
    cache: dict[int, bool] = {}
    neg = 0
    for p in fr:
        if p not in cache:
            cache[p] = mac_adj(p)["mac_ns_adj_signed"] < 0
        neg += cache[p]
    ratio = neg / len(fr)
    print(f"モデル: mac_ns_adj < 0 となる標本の割合 {ratio:.1%}"
          + (f" → 見込みジャンプ間隔 {MCP_PERIOD_S / ratio:.0f} 秒" if neg else ""))
    sys.exit(0 if judgeable else 2)


if __name__ == "__main__":
    main()
