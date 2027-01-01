"""run_segment.sh を、偽のコマンドに置き換えて試す（criteria.md 3.2・3.4・5 章）。

sudo・ethtool・python・systemctl・pgrep・ping などは一時ディレクトリの偽物。実機には触れない。
"""

import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-sync/run_segment.sh"
)
SERIALS = "05520125 05520126 05520128 05520129 41520554 41520556 41520557 09620700"
DEVICES = ("0000:06:01.0", "0000:07:00.0")

# 偽のコマンド。呼ばれたことを $FAKE/calls に書き、$FAKE の下の印で振る舞いを変える
FAKES = {
    "sudo": """
echo "sudo $*" >> "$FAKE/calls"
if [ "$1" = -v ]; then [ ! -e "$FAKE/sudo_v_fails" ]; exit; fi
exec "$@"
""",
    "ethtool": """
echo "ethtool $*" >> "$FAKE/calls"
if [ "$1" = -g ]; then
    printf 'Pre-set maximums:\\nRX:\\t8184\\nCurrent hardware settings:\\nRX:\\t%s\\nTX:\\t4096\\n' "$(cat "$FAKE/rx")"
elif [ "$1" = -G ]; then
    [ ! -e "$FAKE/ethtool_G_fails_$4" ] || exit 1
    echo "$4" > "$FAKE/rx"
fi
""",
    "systemctl": '[ ! -e "$FAKE/inactive_$3" ]\n',
    "pgrep": '[ -e "$FAKE/app_running" ]\n',
    "ping": "exit 0\n",
    "id": 'if [ -e "$FAKE/root" ]; then echo 0; else echo 1000; fi\n',
    "python": """
case "$1" in
*camera_status.py)
    echo camera_status >> "$FAKE/calls"
    n=1
    for s in """ + SERIALS + """; do
        echo "$s 192.168.0.$n ReadWrite Reachable"; n=$((n + 1))
    done
    ;;
*ptp_wait.py)
    echo ptp_wait >> "$FAKE/calls"
    [ -e "$FAKE/ptp_fails" ] || echo "ALL SLAVE"
    ;;
*capture.py)
    echo "capture $*" >> "$FAKE/calls"
    if [ -e "$FAKE/capture_waits" ]; then
        finish() {
            trap '' TERM INT
            /bin/sleep 0.5
            echo "capture_end rx=$(cat "$FAKE/rx")" >> "$FAKE/calls"
            exit 1
        }
        trap finish TERM INT
        touch "$FAKE/capture_started"
        while :; do /bin/sleep 0.05; done
    fi
    [ ! -e "$FAKE/aer_during_capture" ] || \\
        echo "TOTAL_ERR_FATAL 1" > "$FAKE/sys/bus/pci/devices/0000:07:00.0/aer_dev_fatal"
    [ ! -e "$FAKE/app_starts" ] || touch "$FAKE/app_running"
    echo "capture_end rx=$(cat "$FAKE/rx")" >> "$FAKE/calls"
    [ ! -e "$FAKE/capture_fails" ]
    ;;
esac
""",
}


@pytest.fixture
def fake(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in FAKES.items():
        path = bindir / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(0o755)
    (tmp_path / "rx").write_text("4096\n")
    (tmp_path / "calls").write_text("")
    sysroot = tmp_path / "sys"
    (sysroot / "class/net/enp7s0").mkdir(parents=True)
    (sysroot / "class/net/enp7s0/carrier").write_text("1\n")
    for dev in DEVICES:
        d = sysroot / "bus/pci/devices" / dev
        d.mkdir(parents=True)
        (d / "current_link_speed").write_text("5.0 GT/s PCIe\n")
        (d / "current_link_width").write_text("2\n")
        (d / "aer_dev_fatal").write_text("Undefined 0\nTOTAL_ERR_FATAL 0\n")
        (d / "aer_dev_nonfatal").write_text("Undefined 0\nTOTAL_ERR_NONFATAL 0\n")
    return tmp_path


def _env(fake, cam_wait_limit="10"):
    env = dict(os.environ)
    env.update(
        PATH=f"{fake / 'bin'}:{env['PATH']}",
        FAKE=str(fake),
        SYS_ROOT=str(fake / "sys"),
        PY=str(fake / "bin/python"),
        CAPTURE="fake_capture.py",
        RESULTS_DIR=str(fake / "results"),
        # SECONDS は整数なので、1 秒にすると 3 回見る前に時間切れになることがある
        CAM_WAIT_LIMIT=cam_wait_limit,
        CAM_WAIT_INTERVAL="0.01",
        PTP_SETTLE="0",
    )
    return env


def run(fake, *args, cam_wait_limit="10"):
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        env=_env(fake, cam_wait_limit),
        capture_output=True,
        text=True,
        timeout=60,
    )


def calls(fake):
    return (fake / "calls").read_text().splitlines()


def rx_changes(fake):
    return [c.split()[-1] for c in calls(fake) if c.startswith("sudo ethtool -G")]


def captures(fake):
    return [c for c in calls(fake) if c.startswith("capture ")]


def test_segment_runs_all_and_restores_rx(fake):
    r = run(fake, "1")
    assert r.returncode == 0, r.stdout
    assert rx_changes(fake) == ["2048", "4096", "8184", "4096"]
    labels = [c.split()[-1] for c in captures(fake)]
    assert labels == ["s1-1-2048", "s1-2-4096", "s1-3-8184"]
    assert "--sync --fps 50 --expect-rx 2048 --duration 300" in captures(fake)[0]
    assert (fake / "rx").read_text().strip() == "4096"
    assert "s1-3-8184" in (fake / "results/s1-run.log").read_text()


def test_start_run_and_no_change_when_rx_matches(fake):
    r = run(fake, "2", "3")
    assert r.returncode == 0, r.stdout
    assert [c.split()[-1] for c in captures(fake)] == ["s2-3-2048"]
    assert rx_changes(fake) == ["2048", "4096"]


@pytest.mark.parametrize("args", [(), ("4",), ("1", "0"), ("1", "1", "1")])
def test_bad_arguments_change_nothing(fake, args):
    r = run(fake, *args)
    assert r.returncode != 0
    assert calls(fake) == []


@pytest.mark.parametrize(
    "marker",
    [
        "root",
        "app_running",
        "inactive_ptp4l-gm",
        "inactive_phc2sys-gm",
        "inactive_ic4-gentl-gev",
        "sudo_v_fails",
    ],
)
def test_precheck_failure_changes_nothing(fake, marker):
    (fake / marker).touch()
    (fake / "rx").write_text("2048\n")  # 後始末の戻しも行わないこと
    r = run(fake, "1")
    assert r.returncode != 0
    assert not [c for c in calls(fake) if "-G" in c]
    assert not captures(fake)


@pytest.mark.parametrize(
    "path, text",
    [
        ("0000:06:01.0/current_link_speed", "8.0 GT/s PCIe\n"),
        ("0000:07:00.0/current_link_width", "1\n"),
        ("0000:07:00.0/aer_dev_fatal", "garbage\n"),
    ],
)
def test_pcie_precheck_failure_changes_nothing(fake, path, text):
    (fake / "sys/bus/pci/devices" / path).write_text(text)
    r = run(fake, "1")
    assert r.returncode != 0
    assert rx_changes(fake) == []


def test_capture_failure_stops_and_restores(fake):
    (fake / "capture_fails").touch()
    r = run(fake, "1")
    assert r.returncode != 0
    assert len(captures(fake)) == 1
    assert rx_changes(fake) == ["2048", "4096"]


def test_ptp_failure_stops_and_restores(fake):
    (fake / "ptp_fails").touch()
    r = run(fake, "1")
    assert r.returncode != 0
    assert captures(fake) == []
    assert rx_changes(fake) == ["2048", "4096"]


def test_camera_wait_does_not_open_without_carrier(fake):
    (fake / "sys/class/net/enp7s0/carrier").write_text("0\n")
    r = run(fake, "1", cam_wait_limit="1")
    assert r.returncode != 0
    assert "camera_status" not in calls(fake)
    assert captures(fake) == []
    assert rx_changes(fake) == ["2048", "4096"]


def test_aer_increase_stops(fake):
    (fake / "aer_during_capture").touch()
    r = run(fake, "1")
    assert r.returncode != 0
    assert "訂正できないエラー" in r.stdout
    assert len(captures(fake)) == 1
    assert rx_changes(fake) == ["2048", "4096"]


def test_app_running_at_cleanup_keeps_rx(fake):
    (fake / "app_starts").touch()
    (fake / "capture_fails").touch()
    r = run(fake, "1")
    assert r.returncode != 0
    assert rx_changes(fake) == ["2048"]
    assert "sudo ethtool -G enp7s0 rx 4096" in r.stdout


def test_restore_failure_shows_command(fake):
    (fake / "ethtool_G_fails_4096").touch()
    (fake / "capture_fails").touch()
    r = run(fake, "1")
    assert r.returncode != 0
    assert "sudo ethtool -G enp7s0 rx 4096" in r.stdout
    assert (fake / "rx").read_text().strip() == "2048"


@pytest.mark.parametrize(
    "signum, whole_group",
    [
        (signal.SIGINT, True),
        (signal.SIGINT, False),
        (signal.SIGTERM, False),
        (signal.SIGHUP, False),
        (signal.SIGHUP, True),  # 端末を閉じた場合
    ],
)
def test_interrupt_waits_for_capture_then_restores(fake, signum, whole_group):
    (fake / "capture_waits").touch()
    proc = subprocess.Popen(
        ["bash", str(SCRIPT), "1"],
        env=_env(fake),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 30
        while not (fake / "capture_started").exists():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        if whole_group:
            os.killpg(proc.pid, signum)
        else:
            proc.send_signal(signum)
        out, _ = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
    assert proc.returncode != 0, out
    log = calls(fake)
    end = log.index("capture_end rx=2048")  # 測定が終わるまで RX は変わらない
    assert log.index("sudo ethtool -G enp7s0 rx 4096") > end, out
    assert len(captures(fake)) == 1
    assert (fake / "rx").read_text().strip() == "4096"
