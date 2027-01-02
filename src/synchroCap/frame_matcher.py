"""
同じ瞬間の画像の突き合わせ（feat-028）

全カメラの画像を、撮影時刻から同じ瞬間のものどうしで 1 組にする判定だけを行う。
カメラ・ファイル・スレッドは使わない。
設計書: docs/issues/feat-028-frame-matching/design.md
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Sequence


@dataclass
class Group:
    index: int            # 0 から始まる瞬間の番号
    instant_ns: int       # この瞬間の、補正した時刻
    items: List[Optional[Any]]  # カメラの順。届かなければ None


class FrameMatcher:
    """
    時刻はすべて整数の ns。各カメラの撮影時刻から、露光時間と一定の遅れを引いた値
    （補正した時刻）を渡す。
    """

    def __init__(self, cameras: int, start_ns: int, interval_ns: int, total: int, wait_ns: int,
                 discard: Callable[[Any], None]) -> None:
        self._heads = [deque() for _ in range(cameras)]   # (補正した時刻, 画像, 受け取った時刻)
        self._active = [True] * cameras
        self._last_ns = start_ns - interval_ns            # 直前の瞬間
        self._next_index = 0
        self.late_counts = [0] * cameras
        self._interval_ns = interval_ns
        self._total = total
        self._wait_ns = wait_ns
        self._discard = discard

    @property
    def finished(self) -> bool:
        return self._next_index >= self._total

    def push(self, camera: int, time_ns: int, item: Any, now_ns: int) -> None:
        """受け取った画像を加える。now_ns は PC の単調時計"""
        if not self._active[camera]:
            self._discard(item)
            return
        self._heads[camera].append((time_ns, item, now_ns))

    def retire(self, camera: int) -> None:
        """このカメラを待つのをやめ、持っている画像を捨てる"""
        self._active[camera] = False
        self._discard_all(camera)

    def next_group(self, now_ns: int, wall_ns: int, drained: Sequence[bool]) -> Optional[Group]:
        """書いてよい次の瞬間の組を返す。まだ待つなら None

        now_ns（単調時計）と wall_ns（PC の時刻）は、今回の取り出しを始める前に読んだ値。
        drained はカメラごとに、その取り出しで、届いている画像をすべて取り出し終えたか。
        """
        if self.finished:
            return None

        # 直前の瞬間以前の画像は、遅れて届いたか 2 枚目なので捨てる
        for camera, head in enumerate(self._heads):
            while head and 2 * (head[0][0] - self._last_ns) < self._interval_ns:
                self._discard(head.popleft()[1])
                self.late_counts[camera] += 1

        expected_ns = self._last_ns + self._interval_ns
        items: List[Optional[Any]] = [None] * len(self._heads)

        if not any(self._heads):
            if any(active and not done for active, done in zip(self._active, drained)):
                return None  # まだ取り出していない画像がある
            if wall_ns - expected_ns <= self._wait_ns:
                return None
            return self._make_group(expected_ns, items)

        missing = [camera for camera, head in enumerate(self._heads) if self._active[camera] and not head]
        if missing:
            if any(not drained[camera] for camera in missing):
                return None
            if max(now_ns - head[0][2] for head in self._heads if head) <= self._wait_ns:
                return None

        ref_ns = min(head[0][0] for head in self._heads if head)
        if 2 * (ref_ns - self._last_ns) >= 3 * self._interval_ns:
            # 次の瞬間は全カメラが欠けている。先頭の画像は残す
            return self._make_group(expected_ns, items)

        for camera, head in enumerate(self._heads):
            if head and 2 * (head[0][0] - ref_ns) < self._interval_ns:
                items[camera] = head.popleft()[1]
        return self._make_group(ref_ns, items)

    def close(self) -> None:
        """持っている画像をすべて捨てる"""
        for camera in range(len(self._heads)):
            self._discard_all(camera)

    def _make_group(self, instant_ns: int, items: List[Optional[Any]]) -> Group:
        group = Group(self._next_index, instant_ns, items)
        self._last_ns = instant_ns
        self._next_index += 1
        return group

    def _discard_all(self, camera: int) -> None:
        head = self._heads[camera]
        while head:
            self._discard(head.popleft()[1])
