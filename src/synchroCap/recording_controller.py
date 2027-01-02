"""
録画制御モジュール

PTP同期された複数カメラの同時録画を管理する。
設計書: feature_design.md
"""

from __future__ import annotations

import csv
import math
import os
import queue
import struct
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, BinaryIO, Callable, Dict, List, Optional, TextIO, Tuple

import imagingcontrol4 as ic4

from frame_matcher import FrameMatcher


# =============================================================================
# SRAW file format constants
# =============================================================================

SRAW_MAGIC = b'SRAW'
FRAM_MAGIC = b'FRAM'
SRAW_VERSION = 1
PIXEL_FORMAT_BAYER_GR8 = 0
DEFAULT_FRAMES_PER_FILE = 1000


# =============================================================================
# Phase 1: データ構造
# =============================================================================

class RecordingState(Enum):
    """録画状態を表す列挙型"""
    IDLE = "idle"                # 待機中
    PREPARING = "preparing"      # PTP待機・オフセット計算中
    SCHEDULED = "scheduled"      # スケジュール確定、開始待ち
    RECORDING = "recording"      # 録画中
    STOPPING = "stopping"        # 停止処理中
    ERROR = "error"              # エラー発生


class OutputFormat(Enum):
    """出力フォーマット"""
    MP4 = "mp4"
    RAW = "raw"


@dataclass
class RecordingSlot:
    """各カメラスロットの録画コンテキスト"""
    serial: str
    grabber: ic4.Grabber
    display: Optional[Any] = None  # ic4.Display (ライブビュー用)
    recording_sink: Optional[ic4.QueueSink] = None
    recording_listener: Optional[ic4.QueueSinkListener] = None
    ffmpeg_proc: Optional[subprocess.Popen] = None
    output_path: Optional[Path] = None
    frame_count: int = 0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    trigger_interval_fps: float = 50.0  # Action Scheduler用トリガー間隔
    # CSV関連
    csv_path: Optional[Path] = None
    csv_file: Optional[TextIO] = None
    csv_writer: Optional[Any] = None
    csv_buffer: List[List] = field(default_factory=list)
    # Raw録画関連
    raw_file: Optional[BinaryIO] = None
    raw_file_start_frame: int = 0
    raw_files_created: List[str] = field(default_factory=list)
    # 録画の結果の確認（feat-027）
    problems: List[str] = field(default_factory=list)
    last_frame_number: int = 0  # 最後に受け取ったフレームの番号
    missing_count: int = 0      # 番号の抜けの合計
    # 同じ瞬間の画像の突き合わせ（feat-028）
    timestamp_delay_ns: int = 0  # 瞬間から撮影時刻までの遅れ（露光時間 + 一定の遅れ）
    write_queue: queue.SimpleQueue = field(default_factory=queue.SimpleQueue)
    writer_done: threading.Event = field(default_factory=threading.Event)
    filled_count: int = 0   # 埋めた枚数


class _RecordingQueueSinkListener(ic4.QueueSinkListener):
    """録画用QueueSinkリスナー"""

    def sink_connected(
        self, sink: ic4.QueueSink, image_type: ic4.ImageType, min_buffers_required: int
    ) -> bool:
        return True

    def sink_disconnected(self, sink: ic4.QueueSink) -> None:
        pass

    def frames_queued(self, sink: ic4.QueueSink) -> None:
        # フレーム処理は録画スレッドで行うため、ここでは何もしない
        pass


# =============================================================================
# SRAW ヘッダ書き込み関数
# =============================================================================


def _write_file_header(
    file: BinaryIO,
    serial: str,
    recording_start_ns: int,
    width: int,
    height: int,
    pixel_format: int,
) -> None:
    """SRAWファイルヘッダ (40 bytes) を書き込む"""
    serial_bytes = serial.encode('ascii')[:15].ljust(16, b'\x00')
    header = struct.pack(
        '<4sI16sqHHHH',
        SRAW_MAGIC,
        SRAW_VERSION,
        serial_bytes,
        recording_start_ns,
        width,
        height,
        pixel_format,
        0,  # reserved
    )
    file.write(header)


def _write_frame_header(
    file: BinaryIO,
    payload_size: int,
    frame_index: int,
    timestamp_ns: int,
) -> None:
    """SRAWフレームヘッダ (24 bytes) を書き込む"""
    header = struct.pack(
        '<4sIQq',
        FRAM_MAGIC,
        payload_size,
        frame_index,
        timestamp_ns,
    )
    file.write(header)


# =============================================================================
# Phase 2: RecordingController 基本構造
# =============================================================================

class RecordingController:
    """
    録画のライフサイクル全体を管理するクラス

    使用方法:
        controller = RecordingController()
        success = controller.prepare(slots, start_delay_s=8, duration_s=30)
        if success:
            controller.start()
    """

    # 定数
    PTP_SLAVE_TIMEOUT_S = 30.0
    PTP_POLL_INTERVAL_S = 1.0
    QUEUE_BUFFER_COUNT = 500
    CSV_FLUSH_INTERVAL = 10
    FFMPEG_WAIT_TIMEOUT_S = 10
    CLOCK_LIMIT_MS = 1.0  # カメラと PC の時計の差の上限（bug-018）
    CLOCK_REPEAT = 5      # 1 台あたりの、時計を測る回数
    SHORTAGE_TOLERANCE_S = 0.1
    STOP_MARGIN_S = 1.0
    CHECK_TIMEOUT_S = 5.0
    MATCH_WAIT_S = 1.0
    MATCH_MAX_FPS = 200.0
    MATCH_POP_LIMIT = 10
    TIMESTAMP_DELAY_NS = 2_170_000  # 露光時間を除いた、瞬間から撮影時刻までの遅れ（feat-028 の測定）

    def __init__(self, on_state_changed: Optional[Callable[[RecordingState, str], None]] = None):
        """
        Args:
            on_state_changed: 状態変更時のコールバック (state, message) -> None
        """
        self._state = RecordingState.IDLE
        self._slots: List[RecordingSlot] = []
        self._start_delay_s: float = 0.0
        self._duration_s: float = 0.0
        self._output_dir: Optional[Path] = None
        self._threads: Dict[str, threading.Thread] = {}
        self._host_target_ns: int = 0
        self._start_monotonic: float = 0.0
        self._on_state_changed = on_state_changed
        self._error_message: str = ""
        self._output_format: OutputFormat = OutputFormat.MP4
        self._frames_per_file: int = DEFAULT_FRAMES_PER_FILE
        self._stop_event = threading.Event()
        self._problems: List[str] = []
        self._stop_elapsed_s: Optional[float] = None
        self._total_frames: int = 0    # 予定枚数（feat-028）
        self._matched_count: int = 0   # 突き合わせた瞬間の数（feat-028）

    # -------------------------------------------------------------------------
    # 公開メソッド
    # -------------------------------------------------------------------------

    def get_state(self) -> RecordingState:
        """現在の状態を取得"""
        return self._state

    def get_error_message(self) -> str:
        """エラーメッセージを取得"""
        return self._error_message

    def is_recording(self) -> bool:
        """録画中かどうか"""
        return self._state in (RecordingState.SCHEDULED, RecordingState.RECORDING)

    def get_elapsed_s(self) -> float:
        """開始予定時刻からの経過秒数を返す。開始前は負（feat-026）。録画中（RECORDING）にだけ意味がある"""
        return time.monotonic() - self._start_monotonic

    def get_problems(self) -> List[str]:
        """直前の録画の問題。1 台 1 行。なければ空のリスト（feat-027）"""
        return list(self._problems)

    def get_output_dir(self) -> Optional[Path]:
        """録画の保存先を返す（feat-027）"""
        return self._output_dir

    def prepare(
        self,
        slots: List[Dict[str, Any]],
        start_delay_s: float,
        duration_s: float,
        output_format: OutputFormat = OutputFormat.MP4,
        frames_per_file: int = DEFAULT_FRAMES_PER_FILE,
    ) -> bool:
        """
        録画準備を行う

        Args:
            slots: MultiViewWidgetのスロット情報リスト
            start_delay_s: 開始遅延（秒）
            duration_s: 録画時間（秒）
            output_format: 出力フォーマット（MP4 or RAW）
            frames_per_file: Rawファイル1つあたりのフレーム数

        Returns:
            準備成功したかどうか
        """
        if self._state != RecordingState.IDLE:
            self._set_error("Recording is already in progress")
            return False
        self._stop_event.clear()
        self._problems = []
        self._total_frames = 0
        self._matched_count = 0
        self._stop_elapsed_s = None

        self._start_delay_s = start_delay_s
        self._duration_s = duration_s
        self._output_format = output_format
        self._frames_per_file = frames_per_file
        self._slots = []
        self._threads = {}
        self._error_message = ""

        # 出力ディレクトリ作成
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self._output_dir = Path("captures") / timestamp
        try:
            self._output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self._set_error(f"Failed to create output directory: {e}")
            return self._abort_prepare()

        # スロットからRecordingSlotを構築
        for slot in slots:
            grabber = slot.get("grabber")
            if not isinstance(grabber, ic4.Grabber):
                continue
            if not grabber.is_device_valid:
                continue

            try:
                device_info = grabber.device_info
                serial = getattr(device_info, "serial", None) or getattr(device_info, "serial_number", "unknown")
            except ic4.IC4Exception:
                continue

            trigger_interval_fps = slot.get("trigger_interval_fps", 50.0)
            recording_slot = RecordingSlot(
                serial=str(serial),
                grabber=grabber,
                display=slot.get("display"),
                trigger_interval_fps=float(trigger_interval_fps),
            )
            self._slots.append(recording_slot)

        if not self._slots:
            self._set_error("No valid cameras found")
            return self._abort_prepare()

        self._set_state(RecordingState.PREPARING, f"Preparing {len(self._slots)} cameras...")

        # Phase 3: PTP Slave待機
        if not self._wait_all_slaves():
            return self._abort_prepare()

        # 同じ瞬間の画像を突き合わせられる設定か確かめる（feat-028）
        if self._output_format == OutputFormat.MP4 and not self._check_matching_conditions():
            return self._abort_prepare()

        # Phase 4: 時計の確認とスケジュール設定
        if not self._calculate_and_schedule():
            return self._abort_prepare()

        # Phase 5: ffmpeg起動と録画sink準備
        if not self._setup_recording():
            return self._abort_prepare()

        self._set_state(RecordingState.SCHEDULED, f"Scheduled to start in {start_delay_s:.1f}s")
        return True

    def _abort_prepare(self) -> bool:
        """録画準備の失敗後に後始末をし、次の録画を始められる状態に戻す（bug-017）"""
        self._cleanup(wait_until_saved=False)
        # 失敗は _set_error() で通知済み。IDLE を通知すると画面側が録画の完了として扱うため、通知しない
        self._state = RecordingState.IDLE
        return False

    def start(self) -> bool:
        """
        録画スレッドを開始する
        prepare()成功後に呼び出す

        Returns:
            開始成功したかどうか
        """
        if self._state != RecordingState.SCHEDULED:
            self._set_error("Not in scheduled state")
            return False

        # 各カメラの録画スレッドを開始
        for slot in self._slots:
            thread = threading.Thread(
                target=self._worker,
                args=(slot,),
                name=f"CaptureThread-{slot.serial}",
                daemon=True,
            )
            self._threads[slot.serial] = thread
            thread.start()

        # MP4 は、全カメラの画像を突き合わせてから書く（feat-028）
        if self._output_format == OutputFormat.MP4:
            matcher_thread = threading.Thread(
                target=self._match_frames,
                name="FrameMatcher",
                daemon=True,
            )
            self._threads["matcher"] = matcher_thread
            matcher_thread.start()

        self._set_state(RecordingState.RECORDING, "Recording...")

        # 録画終了を監視するスレッドを開始
        monitor_thread = threading.Thread(
            target=self._monitor_completion,
            name="RecordingMonitor",
            daemon=True,
        )
        monitor_thread.start()

        return True

    def request_stop(self) -> None:
        """録画の打ち切りを要求する。すぐに戻り、終わりは状態 IDLE の通知で分かる（feat-025）"""
        self._log("Stop requested")
        if self._stop_elapsed_s is None:
            self._stop_elapsed_s = self.get_elapsed_s()
        self._stop_event.set()

    # -------------------------------------------------------------------------
    # Phase 3: PTP Slave待機
    # -------------------------------------------------------------------------

    def _wait_all_slaves(self) -> bool:
        """全カメラがPTP Slave状態になるまで待機"""
        deadline = time.monotonic() + self.PTP_SLAVE_TIMEOUT_S
        total = len(self._slots)

        while time.monotonic() < deadline:
            slave_count = 0
            master_count = 0
            other_count = 0

            for slot in self._slots:
                status = self._get_ptp_status(slot.grabber)
                if status == "Slave":
                    slave_count += 1
                elif status == "Master":
                    master_count += 1
                else:
                    other_count += 1

            if slave_count == total:
                self._log(f"PTP OK: all {total} cameras are Slave")
                return True

            self._set_state(
                RecordingState.PREPARING,
                f"Waiting for PTP... (Slave: {slave_count}/{total})"
            )
            time.sleep(self.PTP_POLL_INTERVAL_S)

        self._set_error(
            f"PTP synchronization failed. Slave: {slave_count}, Master: {master_count}, Other: {other_count}"
        )
        return False

    def _get_ptp_status(self, grabber: ic4.Grabber) -> Optional[str]:
        """カメラのPTPステータスを取得"""
        for prop_name in ["PtpStatus", "GevIEEE1588Status"]:
            try:
                return str(grabber.device_property_map.get_value_str(prop_name))
            except ic4.IC4Exception:
                continue
        return None

    def _check_matching_conditions(self) -> bool:
        """同じ瞬間の画像を突き合わせられる設定か確かめ、予定枚数と撮影時刻の遅れを決める（feat-028）"""
        fps = self._slots[0].trigger_interval_fps
        if any(slot.trigger_interval_fps != fps for slot in self._slots):
            self._set_error(
                "Trigger intervals differ between cameras: "
                + ", ".join(f"{slot.serial} {slot.trigger_interval_fps} fps" for slot in self._slots)
            )
            return False
        if fps > self.MATCH_MAX_FPS:
            self._set_error(
                "MP4 recording supports up to 200 fps: " + ", ".join(slot.serial for slot in self._slots)
            )
            return False

        auto = []
        for slot in self._slots:
            try:
                if slot.grabber.device_property_map.get_value_str(ic4.PropId.EXPOSURE_AUTO) != "Off":
                    auto.append(slot.serial)
            except ic4.IC4Exception as e:
                self._set_error(f"Failed to read the exposure of {slot.serial}: {e}")
                return False
        if auto:
            self._set_error("Auto exposure must be off for MP4 recording: " + ", ".join(auto))
            return False

        for slot in self._slots:
            try:
                exposure_us = slot.grabber.device_property_map.get_value_float(ic4.PropId.EXPOSURE_TIME)
            except ic4.IC4Exception as e:
                self._set_error(f"Failed to read the exposure of {slot.serial}: {e}")
                return False
            slot.timestamp_delay_ns = round(exposure_us * 1000) + self.TIMESTAMP_DELAY_NS

        self._total_frames = round(self._duration_s * fps)
        return True

    # -------------------------------------------------------------------------
    # Phase 4: 時計の確認とスケジュール設定
    # -------------------------------------------------------------------------

    def _calculate_and_schedule(self) -> bool:
        """時計の確認と Action Scheduler の設定"""

        # カメラパラメータを取得
        for slot in self._slots:
            try:
                prop_map = slot.grabber.device_property_map
                slot.width = prop_map.get_value_int(ic4.PropId.WIDTH)
                slot.height = prop_map.get_value_int(ic4.PropId.HEIGHT)
                slot.fps = prop_map.get_value_float(ic4.PropId.ACQUISITION_FRAME_RATE)
                self._log(f"[{slot.serial}] {slot.width}x{slot.height} @ {slot.fps:.2f}fps")
            except ic4.IC4Exception as e:
                self._set_error(f"Failed to get camera parameters for {slot.serial}: {e}")
                return False

        # カメラの時計が PC と合っているか確かめる（bug-018）
        if not self._check_camera_clocks():
            return False

        # スケジュール時刻計算
        self._host_target_ns = time.time_ns() + int(self._start_delay_s * 1_000_000_000)
        self._start_monotonic = time.monotonic() + self._start_delay_s  # 画面の秒数の表示用（feat-026）

        # 各カメラにAction Scheduler設定
        for slot in self._slots:
            if not self._configure_action_scheduler(slot):
                return False

        return True

    def _check_camera_clocks(self) -> bool:
        """全カメラの時計が PC と合っているか確かめる。合っていると言えなければ録画を始めない（bug-018）"""
        problems = []
        for slot in self._slots:
            measured = self._measure_clock(slot)
            if measured is None:
                problems.append(f"{slot.serial} (could not read the clock)")
                continue
            offset_ms, error_ms = measured
            self._log(f"[{slot.serial}] clock offset_ms={offset_ms:+.3f}, error_ms={error_ms:.3f}")
            if abs(offset_ms) + error_ms > self.CLOCK_LIMIT_MS:
                problems.append(f"{slot.serial} (offset {offset_ms:+.3f} ms, error {error_ms:.3f} ms)")
        if problems:
            self._set_error(
                f"Camera clocks could not be confirmed to match the PC within {self.CLOCK_LIMIT_MS} ms: "
                + ", ".join(problems)
            )
            return False
        return True

    def _measure_clock(self, slot: RecordingSlot) -> Optional[Tuple[float, float]]:
        """カメラの時計と PC の時計の（ずれ, 誤差の最大）を ms で返す。1 回も読めなければ None（bug-018）"""
        prop_map = slot.grabber.device_property_map
        best: Optional[Tuple[int, int]] = None  # 往復が最も短い回の（往復, ずれ）ns
        for _ in range(self.CLOCK_REPEAT):
            try:
                before_ns = time.time_ns()
                prop_map.set_value(ic4.PropId.TIMESTAMP_LATCH, True)
                after_ns = time.time_ns()
                camera_ns = prop_map.get_value_int(ic4.PropId.TIMESTAMP_LATCH_VALUE)
            except ic4.IC4Exception as e:
                self._log(f"[{slot.serial}] Warning: failed to read the camera clock: {e}")
                continue
            round_trip_ns = after_ns - before_ns
            if round_trip_ns < 0:
                self._log(f"[{slot.serial}] Warning: the PC clock went back while reading the camera clock")
                continue
            if best is None or round_trip_ns < best[0]:
                best = (round_trip_ns, camera_ns - (before_ns + after_ns) // 2)
        if best is None:
            return None
        return best[1] / 1_000_000.0, best[0] / 2 / 1_000_000.0

    def _configure_action_scheduler(self, slot: RecordingSlot) -> bool:
        """Action SchedulerとTrigger設定"""
        prop_map = slot.grabber.device_property_map

        # Trigger設定（device_property_mapを使用）
        try:
            prop_map.set_value(ic4.PropId.TRIGGER_SELECTOR, "FrameStart")
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to set TRIGGER_SELECTOR: {e}")

        try:
            prop_map.set_value(ic4.PropId.TRIGGER_SOURCE, "Action0")
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to set TRIGGER_SOURCE: {e}")

        try:
            prop_map.set_value(ic4.PropId.TRIGGER_MODE, "On")
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to set TRIGGER_MODE: {e}")

        # Action Scheduler設定（これは必須）
        interval_us = round(1_000_000 / slot.trigger_interval_fps)

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_CANCEL, True)
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to cancel action scheduler: {e}")

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_TIME, int(self._host_target_ns))
        except ic4.IC4Exception as e:
            self._set_error(f"Failed to set ACTION_SCHEDULER_TIME for {slot.serial}: {e}")
            return False

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_INTERVAL, interval_us)
        except ic4.IC4Exception as e:
            self._set_error(f"Failed to set ACTION_SCHEDULER_INTERVAL for {slot.serial}: {e}")
            return False

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_COMMIT, True)
        except ic4.IC4Exception as e:
            self._set_error(f"Failed to commit ACTION_SCHEDULER for {slot.serial}: {e}")
            return False

        self._log(f"[{slot.serial}] Scheduled at {self._host_target_ns}, interval={interval_us}us")
        return True

    # -------------------------------------------------------------------------
    # Phase 5: ffmpeg起動と録画sink準備
    # -------------------------------------------------------------------------

    def _setup_recording(self) -> bool:
        """録画用リソース準備（ffmpeg or Rawファイル + sink）"""
        for slot in self._slots:
            # CSV初期化（MP4/Raw共通）
            slot.csv_path = self._output_dir / f"cam{slot.serial}.csv"
            try:
                slot.csv_file = open(slot.csv_path, "w", newline="", encoding="utf-8")
                slot.csv_writer = csv.writer(slot.csv_file)
                header = ["frame_number", "device_timestamp_ns"]
                if self._output_format == OutputFormat.MP4:
                    header.append("filled")
                slot.csv_writer.writerow(header)
                slot.csv_file.flush()
                slot.csv_buffer = []
            except Exception as e:
                self._set_error(f"Failed to create CSV for {slot.serial}: {e}")
                return False

            if self._output_format == OutputFormat.MP4:
                # MP4: 出力パス設定 + ffmpeg起動
                slot.output_path = self._output_dir / f"cam{slot.serial}.mp4"

                ffmpeg_cmd = self._build_ffmpeg_command(slot)
                try:
                    slot.ffmpeg_proc = subprocess.Popen(
                        ffmpeg_cmd,
                        stdin=subprocess.PIPE,
                    )
                except Exception as e:
                    self._set_error(f"Failed to start ffmpeg for {slot.serial}: {e}")
                    return False

                if slot.ffmpeg_proc.stdin is None:
                    self._set_error(f"ffmpeg stdin not available for {slot.serial}")
                    return False
            # Raw: ffmpegは起動しない（ファイルは_worker_raw内で動的に作成）

            # プレビュー停止（MP4/Raw共通）
            try:
                if slot.grabber.is_streaming:
                    slot.grabber.stream_stop()
            except ic4.IC4Exception as e:
                self._log(f"[{slot.serial}] Warning: stream_stop failed: {e}")

            # 録画用sink作成（MP4/Raw共通）
            slot.recording_listener = _RecordingQueueSinkListener()
            slot.recording_sink = ic4.QueueSink(
                slot.recording_listener,
                accepted_pixel_formats=[ic4.PixelFormat.BayerGR8],
            )

            # stream_setup (DEFER)（MP4/Raw共通）
            try:
                slot.grabber.stream_setup(
                    slot.recording_sink,
                    display=slot.display,
                    setup_option=ic4.StreamSetupOption.DEFER_ACQUISITION_START,
                )
                slot.recording_sink.alloc_and_queue_buffers(self.QUEUE_BUFFER_COUNT)
            except ic4.IC4Exception as e:
                self._set_error(f"Failed to setup recording stream for {slot.serial}: {e}")
                return False

            self._log(f"[{slot.serial}] Recording setup complete ({self._output_format.value})")

        # Raw: ディスク使用量の推定表示
        if self._output_format == OutputFormat.RAW:
            self._log_raw_disk_estimate()

        return True

    def _build_ffmpeg_command(self, slot: RecordingSlot) -> List[str]:
        """ffmpegコマンドを構築"""
        return [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-pix_fmt", "bayer_grbg8",
            "-s", f"{slot.width}x{slot.height}",
            "-framerate", f"{slot.trigger_interval_fps}",
            "-i", "-",
            "-vf", "format=yuv420p",
            "-c:v", "hevc_nvenc",
            "-b:v", "2200k",
            "-maxrate", "2200k",
            "-bufsize", "4400k",
            "-preset", "p4",
            str(slot.output_path),
        ]

    def _log_raw_disk_estimate(self) -> None:
        """Raw録画の推定ディスク使用量をログ出力"""
        if not self._slots:
            return
        slot = self._slots[0]
        bytes_per_frame = slot.width * slot.height  # BayerGR8: 1 byte/pixel
        expected_frames = int(self._duration_s * slot.trigger_interval_fps)
        per_cam_bytes = expected_frames * bytes_per_frame
        total_bytes = per_cam_bytes * len(self._slots)
        per_cam_gib = per_cam_bytes / (1024 ** 3)
        total_gib = total_bytes / (1024 ** 3)
        self._log(
            f"[RAW] Estimated size: {per_cam_gib:.2f} GiB/camera, "
            f"total {total_gib:.2f} GiB ({len(self._slots)} cameras)"
        )

    # -------------------------------------------------------------------------
    # Phase 6: 録画スレッドと停止処理
    # -------------------------------------------------------------------------

    def _add_problem(self, slot: RecordingSlot, problem: str) -> None:
        """録画の問題を記録する（feat-027）"""
        slot.problems.append(problem)
        self._log(f"[{slot.serial}] Warning: {problem}")

    def _record_csv(self, slot: RecordingSlot, buf: ic4.ImageBuffer) -> None:
        """書き込みの済んだ Raw のフレームを CSV に記録し、番号の抜けを数える（feat-027）"""
        if slot.csv_writer is None:
            return
        try:
            md = buf.meta_data
            number = md.device_frame_number
            row = [f"{number:05}", md.device_timestamp_ns]
            if number > slot.last_frame_number + 1:
                slot.missing_count += number - slot.last_frame_number - 1
            slot.last_frame_number = number
        except Exception as e:
            self._add_problem(slot, f"failed to write CSV: {e}")
            slot.csv_writer = None
            slot.csv_buffer.clear()
            return
        self._append_csv(slot, row)

    def _append_csv(self, slot: RecordingSlot, row: List) -> None:
        """CSV に 1 行を加える

        失敗したら、そのカメラの CSV への記録をやめる。続けると、後の行が映像とずれるため。
        """
        if slot.csv_writer is None:
            return
        try:
            slot.csv_buffer.append(row)
            if len(slot.csv_buffer) >= self.CSV_FLUSH_INTERVAL:
                slot.csv_writer.writerows(slot.csv_buffer)
                slot.csv_buffer.clear()
                slot.csv_file.flush()
        except Exception as e:
            self._add_problem(slot, f"failed to write CSV: {e}")
            slot.csv_writer = None
            slot.csv_buffer.clear()

    def _match_frames(self) -> None:
        """全カメラの同じ瞬間の画像を組にして、書き込みスレッドに渡す（feat-028）"""
        slots = self._slots
        interval_ns = round(1_000_000 / slots[0].trigger_interval_fps) * 1000
        matcher = FrameMatcher(len(slots), self._host_target_ns, interval_ns, self._total_frames,
                               int(self.MATCH_WAIT_S * 1e9), lambda buf: buf.release())
        try:
            while not matcher.finished and not self._stop_event.is_set():
                now_ns, wall_ns = time.monotonic_ns(), time.time_ns()
                drained = [True] * len(slots)
                for camera, slot in enumerate(slots):
                    if slot.writer_done.is_set():
                        matcher.retire(camera)
                        continue
                    for _ in range(self.MATCH_POP_LIMIT):
                        buf = slot.recording_sink.try_pop_output_buffer()
                        if buf is None:
                            break
                        matcher.push(camera, buf.meta_data.device_timestamp_ns - slot.timestamp_delay_ns, buf,
                                     time.monotonic_ns())
                    else:
                        drained[camera] = False  # 上限まで取り出した。まだ残っているかもしれない
                if all(slot.writer_done.is_set() for slot in slots):
                    break
                while not self._stop_event.is_set():
                    group = matcher.next_group(now_ns, wall_ns, drained)
                    if group is None:
                        break
                    self._matched_count += 1
                    for slot, buf in zip(slots, group.items):
                        slot.write_queue.put((group.index, group.instant_ns, buf))
                time.sleep(0.001)
        except Exception as e:
            for slot in slots:
                self._add_problem(slot, f"frame matching stopped by an error: {e}")
        finally:
            matcher.close()
            self._log(f"Matched {self._matched_count} of {self._total_frames} instants")
            for slot, late in zip(slots, matcher.late_counts):
                if late:
                    self._add_problem(slot, f"{late} late or duplicate frames were discarded")
                slot.write_queue.put(None)

    def _worker(self, slot: RecordingSlot) -> None:
        """録画ワーカースレッド（フォーマットに応じて分岐）"""
        try:
            if self._output_format == OutputFormat.RAW:
                self._worker_raw(slot)
            else:
                self._worker_mp4(slot)
        except Exception as e:
            self._add_problem(slot, f"recording stopped by an error: {e}")
        finally:
            slot.writer_done.set()
            self._stop_camera(slot)

    def _stop_camera(self, slot: RecordingSlot) -> None:
        """撮影とストリームを止める"""
        serial = slot.serial
        grabber = slot.grabber

        try:
            grabber.acquisition_stop()
        except ic4.IC4Exception as e:
            self._log(f"[{serial}] Warning: acquisition_stop failed: {e}")

        try:
            grabber.stream_stop()
        except ic4.IC4Exception as e:
            self._log(f"[{serial}] Warning: stream_stop failed: {e}")

    def _worker_mp4(self, slot: RecordingSlot) -> None:
        """MP4録画ワーカースレッド"""
        serial = slot.serial
        grabber = slot.grabber
        output_stream: BinaryIO = slot.ffmpeg_proc.stdin
        ffmpeg_proc = slot.ffmpeg_proc

        # acquisition開始
        try:
            grabber.acquisition_start()
        except ic4.IC4Exception as e:
            self._add_problem(slot, f"failed to start acquisition: {e}")
            return

        slot.frame_count = 0
        payload = bytes(slot.width * slot.height)  # 直前の画像。最初は黒

        # 突き合わせスレッドから受け取った画像を書くループ（feat-028）
        while True:
            if ffmpeg_proc.poll() is not None:
                self._add_problem(slot, "ffmpeg stopped during recording")
                break
            try:
                item = slot.write_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            index, instant_ns, buf = item
            timestamp_ns = instant_ns + slot.timestamp_delay_ns
            if buf is not None:
                try:
                    timestamp_ns = buf.meta_data.device_timestamp_ns
                    payload = buf.numpy_wrap().tobytes()
                finally:
                    buf.release()
            try:
                output_stream.write(payload)
                output_stream.flush()
            except (OSError, ValueError) as e:
                self._add_problem(slot, f"failed to write video: {e}")
                break
            slot.frame_count += 1
            if buf is None:
                slot.filled_count += 1
            self._append_csv(slot, [f"{index + 1:05}", timestamp_ns, int(buf is None)])

        # 停止処理
        try:
            output_stream.flush()
        except Exception:
            pass

        self._log(f"[{serial}] Recording finished: {slot.frame_count} frames")

    def _worker_raw(self, slot: RecordingSlot) -> None:
        """Raw録画ワーカースレッド"""
        serial = slot.serial
        grabber = slot.grabber
        sink = slot.recording_sink

        # acquisition開始
        try:
            grabber.acquisition_start()
        except ic4.IC4Exception as e:
            self._add_problem(slot, f"failed to start acquisition: {e}")
            return

        end_time = time.monotonic() + self._start_delay_s + self._duration_s
        slot.frame_count = 0
        slot.raw_files_created = []

        # フレーム取得ループ
        while time.monotonic() < end_time and not self._stop_event.is_set():
            buf = sink.try_pop_output_buffer()
            if buf is None:
                time.sleep(0.001)
                continue

            try:
                arr = buf.numpy_wrap()
                payload = arr.tobytes()
                payload_size = len(payload)
                timestamp = buf.meta_data.device_timestamp_ns

                # ファイル分割チェック
                if slot.raw_file is None or (
                    self._frames_per_file > 0
                    and slot.frame_count > 0
                    and slot.frame_count % self._frames_per_file == 0
                ):
                    # 現在のファイルをクローズ
                    if slot.raw_file is not None:
                        try:
                            slot.raw_file.flush()
                            slot.raw_file.close()
                        except Exception as e:
                            self._add_problem(slot, f"failed to close raw file: {e}")
                            slot.raw_file = None
                            break

                    # 新しいファイルを開く
                    slot.raw_file_start_frame = slot.frame_count
                    raw_filename = f"cam{serial}_{slot.frame_count:06d}.raw"
                    raw_path = self._output_dir / raw_filename
                    try:
                        slot.raw_file = open(raw_path, "wb")
                        slot.raw_files_created.append(str(raw_path))
                        self._log(f"[{serial}] New raw file: {raw_filename}")

                        # FileHeader書き込み
                        _write_file_header(
                            slot.raw_file, serial, timestamp,
                            slot.width, slot.height, PIXEL_FORMAT_BAYER_GR8,
                        )
                    except OSError as e:
                        self._add_problem(slot, f"failed to open raw file {raw_filename}: {e}")
                        break

                # FrameHeader + Payload書き込み
                try:
                    _write_frame_header(slot.raw_file, payload_size, slot.frame_count, timestamp)
                    slot.raw_file.write(payload)
                    slot.raw_file.flush()
                    slot.frame_count += 1
                    self._record_csv(slot, buf)
                except OSError as e:
                    self._add_problem(slot, f"failed to write video: {e}")
                    break
            finally:
                buf.release()

        # 停止処理: Rawファイルクローズ
        if slot.raw_file is not None:
            try:
                slot.raw_file.flush()
                slot.raw_file.close()
            except Exception as e:
                self._add_problem(slot, f"failed to close raw file: {e}")
            slot.raw_file = None

        self._log(
            f"[{serial}] Recording finished: {slot.frame_count} frames, "
            f"{len(slot.raw_files_created)} file(s)"
        )

    def _monitor_completion(self) -> None:
        """録画完了を監視するスレッド"""
        # 全スレッドの終了を待機
        for serial, thread in self._threads.items():
            thread.join()

        # 書かれずに残った画像を返す（feat-028）
        for slot in self._slots:
            while True:
                try:
                    item = slot.write_queue.get_nowait()
                except queue.Empty:
                    break
                if item is not None and item[2] is not None:
                    item[2].release()

        # クリーンアップ
        self._set_state(RecordingState.STOPPING, "Finalizing...")
        self._cleanup()
        message = "Recording finished with problems" if self._problems else "Recording complete"
        self._set_state(RecordingState.IDLE, message)

    def _cleanup(self, wait_until_saved: bool = True) -> None:
        """リソースのクリーンアップ"""
        for slot in self._slots:
            # CSV終了処理（MP4/Raw共通）
            if slot.csv_file is not None:
                try:
                    if slot.csv_writer is not None and slot.csv_buffer:
                        slot.csv_writer.writerows(slot.csv_buffer)
                        slot.csv_buffer.clear()
                    slot.csv_file.flush()
                    slot.csv_file.close()
                except Exception as e:
                    self._add_problem(slot, f"CSV close error: {e}")

            if self._output_format == OutputFormat.MP4:
                # ffmpeg終了
                if slot.ffmpeg_proc is not None:
                    try:
                        if slot.ffmpeg_proc.stdin and not slot.ffmpeg_proc.stdin.closed:
                            slot.ffmpeg_proc.stdin.close()
                    except Exception:
                        pass
                    self._wait_ffmpeg(slot, wait_until_saved)
            else:
                # Raw: 安全策 — raw_fileが閉じられていなければ閉じる
                if slot.raw_file is not None:
                    try:
                        slot.raw_file.flush()
                        slot.raw_file.close()
                    except Exception as e:
                        self._add_problem(slot, f"failed to close raw file: {e}")
                    slot.raw_file = None

            # 保険的な停止処理（MP4/Raw共通）
            try:
                if slot.grabber.is_streaming:
                    slot.grabber.acquisition_stop()
                    slot.grabber.stream_stop()
            except ic4.IC4Exception:
                pass

        if wait_until_saved:
            deadline = time.monotonic() + self.CHECK_TIMEOUT_S
            for slot in self._slots:
                self._check_frame_count(slot)
                if self._output_format == OutputFormat.MP4:
                    self._check_mp4(slot, deadline)

        # レポート出力（MP4/Raw共通）
        if self._slots:
            self._log("=== Recording Report ===")
            for slot in self._slots:
                if self._output_format == OutputFormat.MP4:
                    expected = self._total_frames
                else:
                    expected = int(self._duration_s * slot.trigger_interval_fps)
                delta = slot.frame_count - expected
                self._log(f"  [{slot.serial}] frames={slot.frame_count}, expected={expected}, delta={delta:+d}")

        self._problems = [f"{slot.serial}: {'; '.join(slot.problems)}" for slot in self._slots if slot.problems]
        self._slots = []
        self._threads = {}

    def _wait_ffmpeg(self, slot: RecordingSlot, wait_until_saved: bool) -> None:
        """ffmpeg の終了を待つ。wait_until_saved が True なら、終わるまで待ち続ける（feat-025）"""
        while True:
            try:
                code = slot.ffmpeg_proc.wait(timeout=self.FFMPEG_WAIT_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                self._log(f"[{slot.serial}] Warning: ffmpeg is still running")
                if wait_until_saved:
                    continue
                return
            if code != 0:
                if slot.frame_count > 0:
                    self._add_problem(slot, f"ffmpeg exited with code {code}")
                else:
                    self._log(f"[{slot.serial}] Warning: ffmpeg exited with code {code}")
            return

    def _check_frame_count(self, slot: RecordingSlot) -> None:
        """フレームの欠けと、枚数の不足を調べる（feat-027）"""
        if self._output_format == OutputFormat.MP4:
            if slot.filled_count > 0:
                self._add_problem(slot, f"{slot.filled_count} of {slot.frame_count} frames did not arrive and were filled")
            expected = self._matched_count if self._stop_event.is_set() else self._total_frames
            if slot.frame_count < expected:
                self._add_problem(slot, f"only {slot.frame_count} of {expected} frames were recorded")
            return
        if slot.missing_count > 0:
            self._add_problem(slot, f"{slot.missing_count} frames are missing")
        recorded_s = self._duration_s
        if self._stop_elapsed_s is not None:
            recorded_s = min(recorded_s, self._stop_elapsed_s - self.STOP_MARGIN_S)
        # 1e-6 は、小数の計算の誤差で 1 枚ずれるのを防ぐ
        needed = (recorded_s - self.SHORTAGE_TOLERANCE_S) * slot.trigger_interval_fps - 1e-6
        if slot.frame_count + slot.missing_count < needed:
            expected = math.ceil(recorded_s * slot.trigger_interval_fps - 1e-6)
            self._add_problem(slot, f"only {slot.frame_count} of {expected} frames were recorded")

    def _check_mp4(self, slot: RecordingSlot, deadline: float) -> None:
        """MP4 の枚数が、録画した枚数と同じかを調べる（feat-027）"""
        if slot.frame_count == 0:
            return
        count = self._count_mp4_frames(slot.output_path, deadline - time.monotonic())
        if count is None:
            self._add_problem(slot, "the MP4 file could not be read")
        elif count != slot.frame_count:
            self._add_problem(slot, f"the MP4 file has {count} frames, but {slot.frame_count} were recorded")

    def _count_mp4_frames(self, path: Path, timeout_s: float) -> Optional[int]:
        """MP4 の枚数を ffprobe で読む。timeout_s 秒以内に読めなければ None（feat-027）"""
        if timeout_s <= 0:
            self._log(f"Warning: no time left to check {path}")
            return None
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=nb_frames", "-of", "csv=p=0", str(path)],
                capture_output=True, text=True, timeout=timeout_s,
            )
            return int(result.stdout)
        except Exception as e:
            self._log(f"Warning: could not count the frames of {path}: {e}")
            return None

    # -------------------------------------------------------------------------
    # ユーティリティ
    # -------------------------------------------------------------------------

    def _set_state(self, state: RecordingState, message: str) -> None:
        """状態を設定してコールバックを呼び出す"""
        self._state = state
        self._log(f"State: {state.value} - {message}")
        if self._on_state_changed:
            self._on_state_changed(state, message)

    def _set_error(self, message: str) -> None:
        """エラー状態を設定"""
        self._error_message = message
        self._set_state(RecordingState.ERROR, message)

    def _log(self, message: str) -> None:
        """ログ出力"""
        print(f"[RecordingController] {message}")
