"""Tests for feat-028: FrameMatcher.

The numbers in the docstrings are those of the table in design.md 9.1.
No camera, no thread, no real time: all times are made up by the tests.
"""

import random

import pytest

from frame_matcher import FrameMatcher


START = 1_800_000_000_000_000_000
INTERVAL = 33_333_000
WAIT = 1_000_000_000
NOW = 5_000_000_000  # monotonic clock
MS = 1_000_000


class Feed:
    """FrameMatcher fed with images named (camera, frame number)."""

    def __init__(self, cameras: int, total: int, interval: int = INTERVAL) -> None:
        self.cameras = cameras
        self.interval = interval  # the spacing of the images
        self.discarded: list = []
        self.pushed = 0
        self.matcher = FrameMatcher(
            cameras, START, interval, total, WAIT, self.discarded.append)

    def push(self, camera: int, number: int, offset: int = 0,
             now: int = NOW) -> None:
        self.pushed += 1
        self.matcher.push(
            camera, START + number * self.interval + offset,
            (camera, number), now)

    def push_all(self, numbers, now: int = NOW) -> None:
        for number in numbers:
            for camera in range(self.cameras):
                self.push(camera, number, now=now)

    def next(self, now: int = NOW, wall: int = START, drained=None):
        if drained is None:
            drained = [True] * self.cameras
        return self.matcher.next_group(now, wall, drained)

    def drain(self, **kwargs) -> list:
        groups = []
        while True:
            group = self.next(**kwargs)
            if group is None:
                return groups
            groups.append(group)


def _full(cameras: int, number: int) -> list:
    return [(camera, number) for camera in range(cameras)]


def test_normal() -> None:
    """#1"""
    feed = Feed(8, 10)
    feed.push_all(range(10))
    groups = feed.drain()

    assert [g.index for g in groups] == list(range(10))
    assert [g.items for g in groups] == [_full(8, n) for n in range(10)]
    assert [g.instant_ns for g in groups] == [
        START + n * INTERVAL for n in range(10)]
    assert feed.matcher.finished
    assert feed.matcher.late_counts == [0] * 8


def test_one_camera_misses_three_frames() -> None:
    """#2"""
    feed = Feed(3, 10)
    for number in range(10):
        for camera in range(3):
            if camera != 1 or number not in (3, 4, 5):
                feed.push(camera, number)
    groups = feed.drain()  # the monotonic clock does not advance

    expected = [_full(3, n) for n in range(10)]
    for number in (3, 4, 5):
        expected[number][1] = None
    assert [g.items for g in groups] == expected


def test_wait_time() -> None:
    """#3"""
    feed = Feed(2, 10)
    feed.push(0, 0)

    assert feed.next(now=NOW + WAIT) is None
    group = feed.next(now=NOW + WAIT + 1)

    assert group.index == 0
    assert group.items == [(0, 0), None]


def test_late_image() -> None:
    """#4"""
    feed = Feed(2, 10)
    feed.push(0, 0)
    assert feed.next(now=NOW + WAIT + 1) is not None

    feed.push(1, 0)  # arrives after it was decided as missing
    feed.push_all([1])
    group = feed.next()

    assert group.items == _full(2, 1)
    assert group.index == 1
    assert feed.matcher.late_counts == [0, 1]
    assert feed.discarded == [(1, 0)]


def test_duplicate_image() -> None:
    """#5"""
    feed = Feed(2, 10)
    feed.push(0, 0)
    feed.push(0, 0)
    feed.push(1, 0)
    feed.push_all([1])
    groups = feed.drain()

    assert [g.items for g in groups] == [_full(2, 0), _full(2, 1)]
    assert feed.matcher.late_counts == [1, 0]
    assert feed.discarded == [(0, 0)]


def test_all_cameras_miss_two_frames() -> None:
    """#6"""
    feed = Feed(3, 10)
    feed.push_all([0, 1, 4, 5])
    groups = feed.drain()

    assert [g.index for g in groups] == list(range(6))
    assert [g.items for g in groups] == [
        _full(3, 0), _full(3, 1), [None] * 3, [None] * 3,
        _full(3, 4), _full(3, 5)]
    assert [g.instant_ns for g in groups] == [
        START + n * INTERVAL for n in range(6)]


def test_all_miss_and_one_camera_not_arrived_yet() -> None:
    """#7"""
    feed = Feed(3, 10)
    feed.push_all([0, 1])
    assert len(feed.drain()) == 2
    feed.push(0, 4)
    feed.push(2, 4)

    assert feed.next(now=NOW + WAIT) is None

    feed.push(1, 4)
    groups = feed.drain()
    assert [g.index for g in groups] == [2, 3, 4]
    assert [g.items for g in groups] == [[None] * 3, [None] * 3, _full(3, 4)]


def test_nothing_arrives() -> None:
    """#8"""
    feed = Feed(2, 3)
    for index in range(3):
        due = START + index * INTERVAL + WAIT
        assert feed.next(wall=due) is None
        group = feed.next(wall=due + 1)
        assert group.index == index
        assert group.instant_ns == START + index * INTERVAL
        assert group.items == [None, None]

    assert feed.matcher.finished
    assert feed.next(wall=START + 10 * WAIT) is None


def test_nothing_arrives_but_not_drained() -> None:
    """#8a"""
    feed = Feed(2, 3)

    assert feed.next(wall=START + 10 * WAIT, drained=[True, False]) is None
    assert feed.next(wall=START + 10 * WAIT) is not None


def test_missing_camera_not_drained() -> None:
    """#8b"""
    feed = Feed(2, 10)
    feed.push(0, 0)

    assert feed.next(now=NOW + 10 * WAIT, drained=[True, False]) is None
    group = feed.next(now=NOW + 10 * WAIT)

    assert group.items == [(0, 0), None]


def test_first_two_frames_missed_by_all() -> None:
    """#9"""
    feed = Feed(2, 10)
    feed.push_all([2])
    groups = feed.drain()

    assert [g.index for g in groups] == [0, 1, 2]
    assert [g.items for g in groups] == [[None] * 2, [None] * 2, _full(2, 2)]


def test_image_before_start() -> None:
    """#10"""
    feed = Feed(2, 10)
    feed.push(0, -1)
    feed.push_all([0])
    groups = feed.drain()

    assert [g.items for g in groups] == [_full(2, 0)]
    assert feed.discarded == [(0, -1)]
    assert feed.matcher.late_counts == [1, 0]


def test_jitter() -> None:
    """#11"""
    rng = random.Random(28)
    feed = Feed(8, 200)
    for number in range(200):
        for camera in range(8):
            feed.push(camera, number, offset=rng.randint(-MS // 2, MS // 2))
    groups = feed.drain()

    assert [g.items for g in groups] == [_full(8, n) for n in range(200)]
    assert feed.discarded == []


def test_clock_jumps_and_returns() -> None:
    """#12"""
    jump = 4_290_000_000
    feed = Feed(2, 300)
    groups = []
    for number in range(300):
        offset = jump if 10 <= number <= 12 else 0
        for camera in range(2):
            feed.push(camera, number, offset=offset)
        groups += feed.drain()

    assert [g.index for g in groups] == list(range(300))
    assert feed.matcher.finished
    for number in range(10):
        assert groups[number].items == _full(2, number)
    # 4.29 s is 128.7 frames: the numbers are the same again from frame 142
    for number in range(142, 300):
        assert groups[number].items == _full(2, number)


def test_retire() -> None:
    """#13"""
    feed = Feed(2, 10)
    feed.push(1, 0)
    feed.push(1, 1)
    feed.matcher.retire(1)
    assert feed.discarded == [(1, 0), (1, 1)]
    feed.push(1, 2)
    assert feed.discarded == [(1, 0), (1, 1), (1, 2)]

    feed.push(0, 0)
    group = feed.next()  # no wait for the retired camera

    assert group.items == [(0, 0), None]
    assert feed.matcher.late_counts == [0, 0]


def test_close() -> None:
    """#14"""
    feed = Feed(3, 10)
    feed.push_all([0, 1])
    feed.push(0, 2)
    feed.push(0, 3)
    feed.push(0, 3)
    groups = feed.drain()
    feed.matcher.close()

    given = [item for g in groups for item in g.items if item is not None]
    assert len(given) == 6
    assert sorted(given + feed.discarded) == sorted(
        _full(3, 0) + _full(3, 1) + [(0, 2), (0, 3), (0, 3)])
    assert len(given) + len(feed.discarded) == feed.pushed


@pytest.mark.parametrize("low_ms", [0.0, -1.0, -2.0])
def test_camera_difference_at_200_fps(low_ms: float) -> None:
    """#14a"""
    feed = Feed(8, 100, interval=5_000_000)
    offsets = [int((low_ms + 2.0 * camera / 7) * MS) for camera in range(8)]
    for number in range(100):
        for camera in range(8):
            feed.push(camera, number, offset=offsets[camera])
    groups = feed.drain()

    assert [g.items for g in groups] == [_full(8, n) for n in range(100)]
    assert feed.discarded == []


@pytest.mark.parametrize("interval", [INTERVAL, 33_333_333])
def test_one_hour(interval: int) -> None:
    """#15"""
    frames = 108_000
    dropped = [
        lambda n: n % 1009 == 500 or n % 7001 in (3000, 3001),
        lambda n: n % 997 == 100 or n % 7001 == 3000,
    ]
    discarded: list = []
    # The images are 33,333 us apart whatever interval the matcher is given
    matcher = FrameMatcher(2, START, interval, frames, WAIT, discarded.append)
    position = 0
    for number in range(frames):
        for camera in range(2):
            if not dropped[camera](number):
                matcher.push(
                    camera, START + number * INTERVAL, (camera, number), NOW)
        while True:
            group = matcher.next_group(NOW, START, [True, True])
            if group is None:
                break
            assert group.index == position
            assert group.items == [
                None if dropped[camera](position) else (camera, position)
                for camera in range(2)]
            position += 1

    assert position == frames
    assert discarded == []
