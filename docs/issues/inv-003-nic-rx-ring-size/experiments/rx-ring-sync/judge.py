#!/usr/bin/env python3
"""inv-003: 同期撮影の受信バッファの実験の判定の集計（criteria.md 4 章、5 章の末尾）。読み取りのみ。

使い方: judge.py <結果.json を 9 個>
終了コード: 0 = 結論を表示した、1 = 結果がそろっていないので結論を出さない
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VALUES = (2048, 4096, 8184)
RUNS_PER_VALUE = 3
RATIO = 0.8

BETTER = "良い"
WORSE = "悪い"
INCOMPARABLE = "比較できない"
NO_DIFF = "差なし"

UNDECIDED = "判定不能"
NOT_NEEDED = "不要（2048 のままでよい）"
NOT_SOLVED = "受信バッファでは解決しない（どの値でもフレームが欠け、取りこぼしも減らない）"
NEED_4096 = "必要、値は 4096"
NEED_8184 = "必要、値は 8184"

Run = Tuple[int, Optional[float]]  # (F, D)


def _at_most_ratio(x: float, y: float) -> bool:
    """x が y の 0.8 倍以下（ちょうど 0.8 倍を含む）。"""
    return x <= RATIO * y or math.isclose(x, RATIO * y, rel_tol=1e-12)


def compare(a: List[Run], b: List[Run]) -> str:
    """4.2: a から b に変えたとき。上から順に、最初に当てはまったもの。"""
    f_a = sum(f for f, _ in a)
    f_b = sum(f for f, _ in b)
    if f_a >= 1 and f_b == 0:
        return BETTER
    if f_a == 0 and f_b >= 1:
        return WORSE
    d_a = [d for _, d in a]
    d_b = [d for _, d in b]
    if any(d is None for d in d_a + d_b):
        return INCOMPARABLE
    mean_a = sum(d_a) / len(d_a)
    mean_b = sum(d_b) / len(d_b)
    if max(d_b) < min(d_a) and _at_most_ratio(mean_b, mean_a):
        return BETTER
    if max(d_a) < min(d_b) and _at_most_ratio(mean_a, mean_b):
        return WORSE
    return NO_DIFF


def conclude(x: str, y: str, z: str, f_2048: int) -> Tuple[int, str]:
    """4.3: (行の番号, 結論)。上から順に、最初に当てはまったもの。"""
    if x == INCOMPARABLE or y == INCOMPARABLE:
        return 0, UNDECIDED
    if x != BETTER and y != BETTER:
        return (1, NOT_NEEDED) if f_2048 == 0 else (2, NOT_SOLVED)
    if x == BETTER and y == BETTER and z == NO_DIFF:
        return 3, NEED_4096
    if x == BETTER and y == BETTER and z == BETTER:
        return 4, NEED_8184
    if x == NO_DIFF and y == BETTER:
        return 5, NEED_8184
    return 6, UNDECIDED


def group_results(results: List[Tuple[str, Dict[str, Any]]]) -> Dict[int, List[Run]]:
    """有効な回（invalid と error が空）が各値 3 個ずつであることを確かめて (F, D) を返す。"""
    problems: List[str] = []
    grouped: Dict[int, List[Run]] = {v: [] for v in VALUES}
    for name, data in results:
        if data.get("invalid") != [] or data.get("error") != "":
            problems.append(
                f"{name}: 無効の回（invalid={data.get('invalid')} error={data.get('error')!r}）"
            )
            continue
        value = data.get("expect_rx")
        if value not in grouped:
            problems.append(f"{name}: expect_rx が {value}")
            continue
        if data.get("F") is None or "D" not in data:
            problems.append(f"{name}: F か D が無い（--sync の結果ではない）")
            continue
        grouped[value].append((data["F"], data["D"]))
    for value in VALUES:
        if len(grouped[value]) != RUNS_PER_VALUE:
            problems.append(
                f"RX {value} の有効な回が {len(grouped[value])} 個（{RUNS_PER_VALUE} 個必要）"
            )
    if problems:
        raise ValueError("\n".join(problems))
    return grouped


def report(grouped: Dict[int, List[Run]]) -> str:
    lines: List[str] = []
    totals = {v: sum(f for f, _ in grouped[v]) for v in VALUES}
    for v in VALUES:
        d_text = ", ".join("null" if d is None else f"{d:.4f}" for _, d in grouped[v])
        ds = [d for _, d in grouped[v]]
        mean = "null" if any(d is None for d in ds) else f"{sum(ds) / len(ds):.4f}"
        f_text = ", ".join(str(f) for f, _ in grouped[v])
        lines.append(
            f"RX {v}: F = {f_text}（合計 {totals[v]}） D = {d_text}（平均 {mean}）"
        )
    x = compare(grouped[2048], grouped[4096])
    y = compare(grouped[2048], grouped[8184])
    z = compare(grouped[4096], grouped[8184])
    lines.append(f"X（2048 → 4096）: {x}")
    lines.append(f"Y（2048 → 8184）: {y}")
    lines.append(f"Z（4096 → 8184）: {z}")
    row, text = conclude(x, y, z, totals[2048])
    lines.append(f"結論（4.3 の #{row}）: {text}")
    needed = {NEED_4096: 4096, NEED_8184: 8184}.get(text)
    if needed is not None and totals[needed] >= 1:
        lines.append("フレームの欠けは残る")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    expected = len(VALUES) * RUNS_PER_VALUE
    try:
        if len(paths) != expected or len({Path(p).resolve() for p in paths}) != expected:
            raise ValueError(f"結果ファイルを重複なく {expected} 個指定する")
        results = [(p, json.loads(Path(p).read_text(encoding="utf-8"))) for p in paths]
        grouped = group_results(results)
    except (OSError, ValueError) as e:
        print(f"結論を出さない:\n{e}")
        return 1
    print(report(grouped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
