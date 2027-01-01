"""Tests for docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-sync/judge.py.

criteria.md 4.2・4.3・5 章の末尾。
"""

import importlib.util
import json
from pathlib import Path

import pytest

_PATH = (
    Path(__file__).resolve().parent.parent
    / "docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-sync/judge.py"
)
_spec = importlib.util.spec_from_file_location("inv003_judge", _PATH)
judge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge)

B, W, I, N = judge.BETTER, judge.WORSE, judge.INCOMPARABLE, judge.NO_DIFF


def runs(f, d):
    fs = f if isinstance(f, list) else [f, f, f]
    ds = d if isinstance(d, list) else [d, d, d]
    return list(zip(fs, ds))


@pytest.mark.parametrize(
    "a, b, expected",
    [
        # 1: F(a) >= 1 で F(b) = 0（D が null でも良い）
        (runs([1, 0, 0], None), runs(0, 10.0), B),
        # 2: F(a) = 0 で F(b) >= 1
        (runs(0, 10.0), runs([0, 0, 1], None), W),
        # 3: D が null の回がある
        (runs(0, [10.0, None, 10.0]), runs(0, 1.0), I),
        (runs(5, 10.0), runs(5, [1.0, 1.0, None]), I),
        # 4: 完全に分かれ、平均が 0.8 倍以下
        (runs(0, [100.0, 101.0, 102.0]), runs(0, [70.0, 71.0, 72.0]), B),
        (runs(0, 10.0), runs(0, 8.0), B),
        # 5: 逆向き
        (runs(0, [70.0, 71.0, 72.0]), runs(0, [100.0, 101.0, 102.0]), W),
        # 6: 分かれているが 0.8 倍を超える／平均は小さいが重なる／同じ
        (runs(0, 10.0), runs(0, 8.1), N),
        (runs(0, [100.0, 100.0, 100.0]), runs(0, [10.0, 10.0, 100.0]), N),
        (runs(0, 0.0), runs(0, 0.0), N),
    ],
)
def test_compare(a, b, expected):
    assert judge.compare(a, b) == expected


@pytest.mark.parametrize(
    "x, y, z, f2048, row, text",
    [
        (I, B, B, 0, 0, judge.UNDECIDED),
        (B, I, B, 0, 0, judge.UNDECIDED),
        (N, W, I, 0, 1, judge.NOT_NEEDED),
        (N, N, N, 3, 2, judge.NOT_SOLVED),
        (B, B, N, 1, 3, judge.NEED_4096),
        (B, B, B, 1, 4, judge.NEED_8184),
        (N, B, B, 0, 5, judge.NEED_8184),
        (B, B, W, 0, 6, judge.UNDECIDED),
        (B, B, I, 0, 6, judge.UNDECIDED),
        (B, N, W, 0, 6, judge.UNDECIDED),
        (W, B, B, 0, 6, judge.UNDECIDED),
    ],
)
def test_conclude(x, y, z, f2048, row, text):
    assert judge.conclude(x, y, z, f2048) == (row, text)


def _write(tmp_path, per_value, **override):
    paths = []
    for value, values in per_value.items():
        for i, (f, d) in enumerate(values):
            data = {"expect_rx": value, "invalid": [], "error": "", "F": f, "D": d}
            path = tmp_path / f"{value}-{i}.json"
            path.write_text(json.dumps(data))
            paths.append(str(path))
    return paths


def test_main_prints_conclusion(tmp_path, capsys):
    paths = _write(
        tmp_path, {2048: runs(1, 10.0), 4096: runs(0, 5.0), 8184: runs(0, 5.0)}
    )
    assert judge.main(paths) == 0
    out = capsys.readouterr().out
    assert "結論（4.3 の #3）: 必要、値は 4096" in out
    assert "フレームの欠けは残る" not in out
    assert "D = 10.0000, 10.0000, 10.0000" in out


def test_main_notes_remaining_loss(tmp_path, capsys):
    paths = _write(
        tmp_path, {2048: runs(1, 10.0), 4096: runs(1, 5.0), 8184: runs(1, 5.0)}
    )
    assert judge.main(paths) == 0
    assert "フレームの欠けは残る" in capsys.readouterr().out


@pytest.mark.parametrize("key, value", [("invalid", ["(a) x"]), ("error", "boom")])
def test_main_refuses_invalid_run(tmp_path, capsys, key, value):
    paths = _write(
        tmp_path, {2048: runs(0, 1.0), 4096: runs(0, 1.0), 8184: runs(0, 1.0)}
    )
    data = json.loads(Path(paths[0]).read_text())
    data[key] = value
    Path(paths[0]).write_text(json.dumps(data))
    assert judge.main(paths) == 1
    out = capsys.readouterr().out
    assert "結論を出さない" in out and "結論（" not in out


def test_main_refuses_uneven_or_duplicate(tmp_path, capsys):
    paths = _write(
        tmp_path,
        {2048: runs(0, 1.0) + [(0, 1.0)], 4096: runs(0, 1.0)[:2], 8184: runs(0, 1.0)},
    )
    assert judge.main(paths) == 1
    assert judge.main(paths[:8]) == 1
    assert judge.main(paths[:8] + paths[:1]) == 1
    assert "結論（" not in capsys.readouterr().out
