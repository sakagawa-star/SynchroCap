"""Tests for feat-023: Camera Settings Viewer - Exposure Consistency Check.

Pure-logic tests: no QApplication, no real camera. The widget methods under
test do not touch Qt state, so they are invoked without constructing the
widget (unbound call with a stub self where needed).
"""

import dataclasses

import pytest

from ui_camera_settings_viewer import (
    COLUMNS,
    SETTING_COLUMNS,
    CameraSettings,
    CameraSettingsViewerWidget,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _StubSelf:
    """Minimal stand-in for the widget instance in _check_consistency."""

    _check_exposure_consistency = staticmethod(
        CameraSettingsViewerWidget._check_exposure_consistency
    )


def _read_exposure(prop_map, auto_exposure: str) -> str:
    return CameraSettingsViewerWidget._read_exposure(None, prop_map, auto_exposure)


class _PropMapOk:
    """prop_map mock: get_value_float succeeds."""

    def __init__(self, value: float) -> None:
        self._value = value
        self.access_count = 0

    def get_value_float(self, key):
        self.access_count += 1
        return self._value


class _PropMapFail:
    """prop_map mock: get_value_float always raises."""

    def __init__(self) -> None:
        self.access_count = 0

    def get_value_float(self, key):
        self.access_count += 1
        raise ValueError("read failed")


def _make_settings(auto_exposure: str, exposure: str) -> CameraSettings:
    return CameraSettings(
        channel_id=1,
        serial="00000000",
        resolution="1920x1080",
        pixel_format="BayerGR8",
        framerate="60.0",
        trigger_interval="60.0",
        auto_white_balance="Off",
        auto_exposure=auto_exposure,
        exposure=exposure,
        auto_gain="Off",
        ptp_enable="On",
        ptp_status="Slave",
    )


# ---------------------------------------------------------------------------
# _check_exposure_consistency
# ---------------------------------------------------------------------------

check = CameraSettingsViewerWidget._check_exposure_consistency


def test_consistency_all_match_ok():
    assert check(["5000.0", "5000.0", "5000.0"]) is True


def test_consistency_value_mismatch_ng():
    assert check(["5000.0", "4000.0"]) is False


def test_consistency_auto_mixed_ng():
    assert check(["5000.0", "Auto"]) is False


def test_consistency_all_auto_ng():
    assert check(["Auto", "Auto", "Auto"]) is False


def test_consistency_na_mixed_ng():
    assert check(["5000.0", "N/A"]) is False


def test_consistency_all_na_ng():
    assert check(["N/A", "N/A"]) is False


# ---------------------------------------------------------------------------
# _read_exposure
# ---------------------------------------------------------------------------

def test_read_exposure_ae_off_success():
    assert _read_exposure(_PropMapOk(5000.04), "Off") == "5000.0"


def test_read_exposure_ae_continuous_returns_auto_without_access():
    prop_map = _PropMapOk(5000.0)
    assert _read_exposure(prop_map, "Continuous") == "Auto"
    assert prop_map.access_count == 0


def test_read_exposure_ae_once_returns_auto():
    assert _read_exposure(_PropMapOk(5000.0), "Once") == "Auto"


def test_read_exposure_ae_na_returns_na_without_access():
    prop_map = _PropMapOk(5000.0)
    assert _read_exposure(prop_map, "N/A") == "N/A"
    assert prop_map.access_count == 0


def test_read_exposure_read_failure_returns_na():
    assert _read_exposure(_PropMapFail(), "Off") == "N/A"


# ---------------------------------------------------------------------------
# _check_consistency integration
# ---------------------------------------------------------------------------

def _check_consistency(data):
    return CameraSettingsViewerWidget._check_consistency(_StubSelf(), data)


def test_check_consistency_single_camera_all_ok():
    data = [_make_settings("Continuous", "Auto")]
    result = _check_consistency(data)
    assert set(result.keys()) == set(SETTING_COLUMNS)
    assert all(result.values())


def test_check_consistency_two_cameras_exposure_rule_applied():
    # AE設定は両カメラで一致（Continuous）→ 既存ルールならOKだが、
    # exposureは全Autoで専用判定によりNGになること
    data = [
        _make_settings("Continuous", "Auto"),
        _make_settings("Continuous", "Auto"),
    ]
    result = _check_consistency(data)
    assert result["auto_exposure"] is True
    assert result["exposure"] is False


def test_check_consistency_two_cameras_exposure_match_ok():
    data = [
        _make_settings("Off", "5000.0"),
        _make_settings("Off", "5000.0"),
    ]
    result = _check_consistency(data)
    assert result["exposure"] is True


# ---------------------------------------------------------------------------
# Constants / dataclass integrity
# ---------------------------------------------------------------------------

def test_columns_length_matches_setting_columns():
    assert len(COLUMNS) == len(SETTING_COLUMNS) + 1


def test_exposure_column_position():
    assert COLUMNS[7] == "Exposure (µs)"
    assert SETTING_COLUMNS[6] == "exposure"
    assert SETTING_COLUMNS.index("exposure") == SETTING_COLUMNS.index("auto_exposure") + 1


def test_camera_settings_fields_match_setting_columns():
    field_names = [f.name for f in dataclasses.fields(CameraSettings)]
    assert field_names[2:] == SETTING_COLUMNS
