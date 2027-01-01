#!/usr/bin/env python3
"""録画 1 回分の判定（criteria.md 5 章）。読み取りのみ。
使い方: check_recording.py <録画のdir> <raw|mp4> <録画秒数> <monitor の接頭辞（...-tryN）> <stamp.py のログ>
終了コード: 0 合格 / 1 不合格 / 2 無効 / 3 致命的エラーが起きた / 4 条件外での発生（訂正できないエラー）"""
import csv, glob, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

SERIALS = ["05520125", "05520126", "05520128", "05520129", "09620700", "41520554", "41520556", "41520557"]
FPS, W, H = 30, 1920, 1200
DT_NS, TOL_NS = 1e9 / FPS, 100_000       # 間隔の許容 ±0.1 ms（tools/check_csv_continuity.py と同じ）
SPREAD_NS = 10_000_000                   # 番号 1 のフレームの 8 台の時刻の幅
GEN2 = ("5.0", "2", "5.0", "2")
MAX_GAP = 15                             # 記録の行の間隔（秒）


def load(path, cols, problems):
    """TSV を読む。読めない・列がない・時刻が壊れた行は problems に足し、読めた行だけを返す"""
    try:
        with open(path, errors="replace") as f:
            rd = csv.DictReader(f, delimiter="\t")
            if set(cols) - set(rd.fieldnames or []): problems.append(f"{os.path.basename(path)} の列が足りない"); return []
            rows = list(rd)
    except (OSError, csv.Error) as e:
        problems.append(f"{os.path.basename(path)} が読めない {type(e).__name__}"); return []
    good = [r for r in rows if re.fullmatch(r"\d+(\.\d+)?", r["epoch"] or "")]
    if len(good) != len(rows) or not rows: problems.append(f"{os.path.basename(path)} に行がない、または時刻の壊れた行がある")
    return good


def scan_errors(mon, ports, problems):
    """訂正できないエラーを、録画の区間で絞らず monitor.sh の記録の全体から数える。ほかの列や記録が欠けていても、読める値はすべて使う"""
    fatal, nonfatal = [], []
    try:
        with open(f"{mon}-aer.tsv", errors="replace") as f:
            t = [l.rstrip("\n").split("\t") for l in f]
        for i, k in enumerate(t[0] if t else []):
            v = [int(r[i]) for r in t[1:] if len(r) > i and re.fullmatch(r"[0-9]+", r[i])]
            if k.startswith(("fatal", "nonfatal")) and v and max(v) > v[0]:
                (fatal if k.startswith("fatal") else nonfatal).append(f"{k} 増分 {max(v) - v[0]}")
    except OSError as e: problems.append(f"{os.path.basename(mon)} の aer.tsv か kern.log が読めない {type(e).__name__}")
    try:
        with open(f"{mon}-kern.log", errors="replace") as f:
            for l in f:
                if "Uncorrectable" not in l: continue
                if not any(f"0000:{p}" in l for p in ports): print("  参考（ほかの機器）:", l.strip()[:200])
                else: (nonfatal if "Non-Fatal" in l else fatal).append(l.strip()[:200])
    except OSError as e: problems.append(f"{os.path.basename(mon)} の aer.tsv か kern.log が読めない {type(e).__name__}")
    return fatal, nonfatal


def app_session(path, d):
    """録画のディレクトリ名の時刻から、その録画の [(時刻, 行)] を取り出す"""
    t = datetime.strptime(os.path.basename(os.path.normpath(d)), "%Y%m%d-%H%M%S").timestamp()
    lines = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for l in f:
                m = re.match(r"(\d+\.\d+)\t(.*)", l)
                if m: lines.append((float(m[1]), m[2]))
    except OSError:
        return None
    i = [k for k, (e, l) in enumerate(lines) if "State: preparing - Preparing" in l and -1 <= e - t <= 5]
    if len(i) != 1:
        return None
    seg = []
    for e, l in lines[i[0]:]:
        if seg and "State: preparing - Preparing" in l: break
        seg.append((e, l))
        if "State: idle" in l: break
    return seg


def decode(path):
    """全編をデコードし、(復号できた枚数, 終了コード, エラー出力, 大きさと fps)"""
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-nostats", "-progress", "pipe:1", "-i", path, "-map", "0:v:0",
                        "-fps_mode", "passthrough", "-f", "null", "-"], capture_output=True, text=True)
    n = re.findall(r"^frame=\s*(\d+)", r.stdout, re.M)
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,avg_frame_rate",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    return int(n[-1]) if n else 0, r.returncode, (r.stderr + p.stderr).strip(), p.stdout.strip()


def main():
    d, fmt, dur, mon, applog = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]
    need = dur * FPS                     # 評価するのは番号 1〜need
    pre, bad, invalid = [], [], []       # 開始前の違反 / 不合格 / 測定の不備

    # --- 録画の区間（フレームの保存とは独立に、アプリの状態の行から決める）
    ports = ("06:01.0", "07:00.0")
    cols = {"aer": ["epoch"] + [f"{c}_{p}" for p in ports for c in ("speed", "width", "fatal", "nonfatal")],
            "sys": ["epoch", "InDroppedDma", "InErrors", "avail_bytes", "dirty_kB", "enc_util", "ffmpeg_procs"]}
    mon_rows = {n: load(f"{mon}-{n}.tsv", c, invalid) for n, c in cols.items()}
    all_ts = [float(r["epoch"]) for v in mon_rows.values() for r in v]
    fatal, nonfatal = scan_errors(mon, ports, invalid)
    km = None
    try:
        with open(f"{mon}-kern.meta") as f: km = re.match(r"rc=(\d+) since=(\d+) until=(\d+\.\d+)", f.read())
    except OSError: pass
    if km: all_ts += [float(km[2]), float(km[3])]
    seg = app_session(applog, d)
    if not seg:
        pre.append("アプリのログに、この録画の開始の行がない（または複数ある）")
        seg = [(min(all_ts), "[RecordingController] ")] if all_ts else [(0.0, "[RecordingController] ")]
    text = [l for _, l in seg]
    run = [e for e, l in seg if "State: recording" in l]
    done = [e for e, l in seg if "State: idle" in l]
    t0, trec, t1 = seg[0][0], (run[0] if run else None), (done[0] if done else None)
    head = [l for e, l in seg if trec is None or e <= trec]
    if not any("Preparing 8 cameras" in l for l in head): pre.append("8 台で始めていない")
    for s in SERIALS:
        if not any(f"[{s}] {W}x{H} @ 50.00fps" in l for l in head): pre.append(f"{s}: 解像度か上限の fps が違う、またはカメラがない")
        if not any(f"[{s}] Scheduled at" in l and "interval=33333us" in l for l in head): pre.append(f"{s}: 撮影の間隔が 33333 us でない")
        if not any(f"[{s}] Recording setup complete ({fmt})" in l for l in head): pre.append(f"{s}: 録画の準備が終わっていない、または形式が違う")
    if trec is None: pre.append("録画が始まらなかった")
    elif t1 is None: bad.append("録画が正常に終わっていない（idle に戻った行がない）")
    # idle の行がないときは、アプリの出力によらず、記録（monitor.sh）の最後の行までを区間とする
    end = t1 if t1 is not None else max([seg[-1][0]] + all_ts)
    print(f"録画の区間 {datetime.fromtimestamp(t0):%F %T} 〜 {datetime.fromtimestamp(end):%T}{'' if t1 is not None else '（idle の行がないので、記録の最後まで）'}")
    for l in text:
        if re.search(r"terminated unexpectedly|Write error|Failed to|State: error", l): bad.append("アプリの行: " + l)
        elif "Warning" in l or not re.match(r"\[(RecordingController|ptp|multi-view)\]", l): print("  参考の行:", l[:200])

    # --- リンクと、記録が録画の区間を覆っているか
    for name in ("aer", "sys"):
        a = mon_rows[name]; ts = [float(r["epoch"]) for r in a]
        i = [k for k, t in enumerate(ts) if t <= t0]; j = [k for k, t in enumerate(ts) if t >= end]
        if not i or not j: invalid.append(f"{name} の記録が録画の区間を覆っていない")
        a = a[i[-1] if i else 0:(j[0] + 1) if j else None]; ts = [float(r["epoch"]) for r in a]
        if not a: continue
        if max((y - x for x, y in zip(ts, ts[1:])), default=0) > MAX_GAP: invalid.append(f"{name} の記録の間隔が {MAX_GAP} 秒を超える")
        if any(v in (None, "") for r in a for v in r.values()): invalid.append(f"{name} の記録に値の欠けがある")
        num = lambda r, k: int(r[k]) if (r.get(k) or "").isdigit() else None
        span = lambda k: (lambda v: v[-1] - v[0] if v else 0)([x for x in (num(r, k) for r in a) if x is not None])
        if name == "aer":
            link = [(r["speed_06:01.0"], r["width_06:01.0"], r["speed_07:00.0"], r["width_07:00.0"]) for r in a]
            print("リンク", set(link))
            seen = [x for x in link if all(x)]           # 値の欠けた行は測定の不備として上で数える
            if i and all(link[0]) and link[0] != GEN2: pre.append(f"録画の開始前のリンクが Gen2 x2 でない {link[0]}")
            elif set(seen) - {GEN2}: bad.append("録画の間にリンクが Gen2 x2 でない行がある")
            for k in a[0]:
                if k in ("epoch", "time", "phy_mC") or k.startswith(("speed", "width")): continue
                inc = span(k)
                if inc: print(f"{k} 増分 {inc}")
        else:
            mx = lambda k: max((num(r, k) or 0) for r in a)
            print("InDroppedDma 増分", span("InDroppedDma"), "InErrors 増分", span("InErrors"), "Dirty 最大 kB", mx("dirty_kB"),
                  "エンコーダ最大 %", mx("enc_util"), "ffmpeg 最大", mx("ffmpeg_procs"), "空き最後", num(a[-1], "avail_bytes"))
    # 取得に成功した記録（rc=0）が区間を覆うときだけ、「該当なし」を異常なしとみなす
    if not km: invalid.append("カーネルログの取得の記録（kern.meta）がない、または読めない")
    elif km[1] != "0": invalid.append(f"カーネルログの取得に失敗 rc={km[1]}")
    elif float(km[2]) > t0 or (t1 is not None and float(km[3]) < end): invalid.append("カーネルログが録画の区間を覆っていない")

    # --- 出力（録画が始まった回だけ。ファイルやフレームがないことは不合格）
    first, last, start, rows = {}, {}, {}, {}
    n_other = len(bad)                   # これより後に足す不合格の理由が、映像の欠け（5.1 の 1〜5）
    if trec is not None:
        for s in SERIALS:
            try:
                with open(f"{d}/cam{s}.csv") as f:
                    r = [(int(a), int(b)) for a, b in list(csv.reader(f))[1:]]
            except (OSError, ValueError) as e:
                bad.append(f"{s}: CSV が読めない {type(e).__name__}"); rows[s] = 0; continue
            rows[s] = len(r)
            if not r: bad.append(f"{s}: フレーム 0"); continue
            first[s], last[s] = r[0][1], r[-1][1]
            start[s] = r[0][1] - (r[0][0] - 1) * DT_NS   # 先頭が欠けても、番号 1 の時刻に直して比べる
            jumps = [(a, b) for a, b in zip(r, r[1:]) if b[0] - a[0] != 1]
            gaps = [(a, b) for a, b in zip(r, r[1:]) if abs(b[1] - a[1] - DT_NS) > TOL_NS]
            miss = need - len({a for a, _ in r if 1 <= a <= need})
            print(f"{s} 行 {len(r)}（{len(r) - need:+d}） 番号 {r[0][0]}〜{r[-1][0]} 評価区間で欠けた枚数 {miss} 番号の飛び {len(jumps)} "
                  f"間隔の異常 {len(gaps)} 終了までの時間 {end - last[s] / 1e9:.2f} 秒")
            for a, b in (jumps + gaps)[:3]: print(f"   {a} -> {b}")
            if miss: bad.append(f"{s}: 番号 1〜{need} のうち {miss} 枚がない")
            if jumps: bad.append(f"{s}: 番号の飛び {len(jumps)}")
            if gaps: bad.append(f"{s}: 間隔の異常 {len(gaps)}")
        if len(start) == 8:
            sp = max(start.values()) - min(start.values())
            print(f"番号 1 のフレームの時刻の幅 {sp / 1e6:.3f} ms")
            if sp > SPREAD_NS: invalid.append("8 台の撮影の時刻がそろっていない")
        if fmt == "raw":
            out = subprocess.run([sys.executable, "tools/raw_tool.py", "validate", d], capture_output=True, text=True)
            print("\n".join(l for l in out.stdout.splitlines() if "FAIL" in l or "ERROR" in l or "Result" in l), out.stderr[-500:])
            if out.returncode != 0: bad.append(f"raw_tool validate rc={out.returncode}")
            for s in SERIALS:
                fs = glob.glob(f"{d}/cam{s}_*.raw")
                want, got = rows[s] * (W * H + 24) + 40 * len(fs), sum(os.path.getsize(p) for p in fs)
                if not fs or got != want: bad.append(f"{s}: RAW の大きさ {got}、期待 {want}")
        else:
            with ThreadPoolExecutor(4) as ex:
                for s, (n, rc, err, info) in zip(SERIALS, ex.map(decode, [f"{d}/cam{s}.mp4" for s in SERIALS])):
                    print(f"{s} 復号 {n} 枚 rc={rc} {info} {err[:200]}")
                    if rc or err or n != rows[s] or info != f"{W},{H},{FPS}/1": bad.append(f"{s}: MP4 の復号の枚数が CSV と違う、またはエラー、大きさか fps が違う")

    for k, v in (("致命的エラー", fatal), ("致命的でない訂正できないエラー", nonfatal), ("開始前の違反", pre), ("不合格の理由", bad), ("測定の不備", invalid)):
        print(f"{k}: {v or 'なし'}")
    print("映像の欠けの判定（5.1 の 1〜5）:", "判定できない" if pre else "欠けあり" if len(bad) > n_other else "欠けなし")
    # criteria.md 5.2 の優先順位
    if pre: rc = 4 if fatal or nonfatal else 2
    elif fatal: rc = 3
    elif nonfatal or bad: rc = 1
    else: rc = 2 if invalid else 0
    print("機械判定:", ["合格", "不合格", "無効", "致命的エラーが起きた", "条件外での発生"][rc])
    return rc


sys.exit(main())
