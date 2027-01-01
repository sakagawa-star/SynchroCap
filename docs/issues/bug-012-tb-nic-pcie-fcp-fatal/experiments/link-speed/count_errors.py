"""criteria.md 5.1 の換算件数を計算する（判定はしない）。

区間の行に不備（criteria.md 4.4 の (i)(j)(k)）があれば、理由を出して終了コード 1 で終わり、
換算件数は出さない。

使い方: python3 count_errors.py <結果の JSON> <record_aer.sh の tsv>
"""
import csv
import json
import sys
from datetime import datetime

NAMES = ["RxErr", "BadTLP", "BadDLLP", "Rollover", "Timeout"]
PORT = "06:01.0"
MARGIN_S = 10.0  # T0 の後と終わりの前に除く秒数
UNIT_S = 600.0
MIN_WINDOW_S = 570.0
MAX_GAP_S = 15.0


def find_problems(win: list) -> list:
    """区間の全行を調べ、無効の理由の一覧を返す（問題がなければ空）。"""
    if len(win) < 2:
        return [f"(j) 区間の行が {len(win)} 行しかない"]
    problems = []
    dt = float(win[-1]["epoch"]) - float(win[0]["epoch"])
    if dt < MIN_WINDOW_S:
        problems.append(f"(j) 区間の長さ {dt:.1f} 秒 < {MIN_WINDOW_S:.0f} 秒")
    for a, b in zip(win, win[1:]):
        gap = float(b["epoch"]) - float(a["epoch"])
        if gap > MAX_GAP_S:
            problems.append(f"(j) {a['time']} の次の行まで {gap:.1f} 秒")
    for p in (PORT, "07:00.0"):
        links = sorted({(r[f"speed_{p}"] or "", r[f"width_{p}"] or "") for r in win})
        if len(links) != 1 or "" in links[0]:
            problems.append(f"(i) {p} のリンクが一定でない、または読めない: {links}")
        for n in NAMES + ["fatal", "nonfatal"]:
            values = [r[f"{n}_{p}"] or "" for r in win]
            if not all(v.isdigit() for v in values):
                problems.append(f"(j) {n}_{p} が欠けている行がある")
            elif any(int(b) < int(a) for a, b in zip(values, values[1:])):
                problems.append(f"(k) {n}_{p} の累計が減った")
    return problems


def main() -> int:
    with open(sys.argv[1], encoding="utf-8") as f:
        result = json.load(f)
    with open(sys.argv[2], encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    t0 = datetime.fromisoformat(result["t0"]).timestamp()
    start, end = t0 + MARGIN_S, t0 + result["duration_s"] - MARGIN_S
    win = [r for r in rows if start <= float(r["epoch"]) <= end]
    problems = find_problems(win)
    if problems:
        print("無効（換算件数は計算しない）:")
        for text in problems:
            print(f"  {text}")
        return 1
    first, last = win[0], win[-1]
    dt = float(last["epoch"]) - float(first["epoch"])
    gap = max(float(b["epoch"]) - float(a["epoch"]) for a, b in zip(win, win[1:]))
    print(f"T0 {result['t0']}  区間 {first['time']} - {last['time']}  {dt:.1f} 秒  {len(win)} 行  最大の間隔 {gap:.1f} 秒")
    for p in (PORT, "07:00.0"):
        links = sorted({(r[f"speed_{p}"], r[f"width_{p}"]) for r in win})
        print(f"{p} リンク {links}")
        conv = {}
        for n in NAMES:
            d = int(last[f"{n}_{p}"]) - int(first[f"{n}_{p}"])
            conv[n] = d * UNIT_S / dt
            print(f"  {n}: 増分 {d}  換算件数 {conv[n]:.0f}")
        print(f"  受信エラー合計 (RxErr+BadTLP+BadDLLP): 換算件数 {conv['RxErr'] + conv['BadTLP'] + conv['BadDLLP']:.0f}")
        for n in ("fatal", "nonfatal"):
            print(f"  {n}: 増分 {int(last[f'{n}_{p}']) - int(first[f'{n}_{p}'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
