"""feat-028: 8 台・30 fps・1 日分（2,592,000 コマ）の撮影時刻を計算で作り、突き合わせの位置の誤りを数える（design.md 9.2）。

使い方（リポジトリのルートで実行。3 通りを同時に動かす。1 日を途中で区切らない）:
    python3 docs/issues/feat-028-frame-matching/experiments/check_one_day.py

- どの場合も、カメラの間の差とコマごとの揺れ（合わせて ±0.5 ms 以内）を入れ、1 台あたり 0.01% の画像を欠けさせる
- さらに 1 時間ごとに、1 台だけの 2 秒の欠けと、全カメラの 3 秒の欠けを入れる
- exact: 間隔は設定どおり。slow・fast: 実際の間隔が設定より 50 ppm 長い・短い（実測の差は 1 ppm より小さい）
- 合格: 位置の誤り 0、欠けさせた画像だけが None、捨てた画像 0、枚数が 2,592,000
"""
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "synchroCap"))
from frame_matcher import FrameMatcher

CAMERAS, TOTAL, IV, START = 8, 2_592_000, 33_333_000, 1_798_884_357_000_000_000
HOUR = 108_000


def run(case):
    name, ppm, seed = case
    rng = random.Random(seed)
    begin = time.monotonic()
    offsets = [rng.randint(-200_000, 200_000) for _ in range(CAMERAS)]
    lost = [set(rng.sample(range(TOTAL), TOTAL // 10_000)) for _ in range(CAMERAS)]
    for h in range(TOTAL // HOUR):
        lost[h % CAMERAS].update(range(h * HOUR + 30_000, h * HOUR + 30_060))
        for s in lost:
            s.update(range(h * HOUR + 60_000, h * HOUR + 60_090))
    discarded = []
    matcher = FrameMatcher(CAMERAS, START, IV, TOTAL, 1_000_000_000, discarded.append)
    drained = [True] * CAMERAS
    groups = wrong = missing = 0
    jitter, interval = rng.random, IV * (1_000_000 + ppm)
    for k in range(TOTAL + 40):  # 最後の 40 コマは、末尾の欠けを確定させるために時刻だけを進める
        instant = START + k * interval // 1_000_000
        now = instant + 41_000_000
        if k < TOTAL:
            for c in range(CAMERAS):
                if k not in lost[c]:
                    matcher.push(c, instant + offsets[c] + int(jitter() * 600_000) - 300_000, k, now)
        while (g := matcher.next_group(now, now, drained)) is not None:
            wrong += g.index != groups
            for c, item in enumerate(g.items):
                if item is None:
                    missing += 1
                    wrong += g.index not in lost[c]
                else:
                    wrong += item != g.index
            groups += 1
    expected = sum(map(len, lost))
    ok = wrong == 0 and groups == TOTAL and missing == expected and not discarded and not sum(matcher.late_counts)
    return (f"{'PASS' if ok else 'FAIL'} {name}: groups={groups} wrong={wrong} filled={missing}/{expected} "
            f"discarded={len(discarded)} late={sum(matcher.late_counts)} ({time.monotonic() - begin:.0f} s)")


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as pool:
        for line in pool.map(run, [("exact", 0, 1), ("slow +50ppm", 50, 2), ("fast -50ppm", -50, 3)]):
            print(line, flush=True)
