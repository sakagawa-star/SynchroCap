"""Tests for feat-024: Camera Settings Viewer - PTP Consistency Check.

Pure-logic tests: no QApplication, no real camera. The widget methods under
test do not touch Qt state, so they are invoked without constructing the
widget (unbound call with a stub self where needed).
"""

import dataclasses

import pytest

from ui_camera_settings_viewer import (
    ABSOLUTE_CHECK_COLUMNS,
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


class _PropMap:
    """prop_map mock: returns per-key values, raises for missing keys."""

    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def get_value_str(self, key):
        if key in self._values:
            return self._values[key]
        raise ValueError(f"no such node: {key}")


def _read_ptp_enable(prop_map) -> str:
    return CameraSettingsViewerWidget._read_ptp_enable(None, prop_map)


def _read_ptp_status(prop_map) -> str:
    return CameraSettingsViewerWidget._read_ptp_status(None, prop_map)


def _make_settings(
    ptp_enable: str = "On",
    ptp_status: str = "Slave",
    framerate: str = "60.0",
) -> CameraSettings:
    return CameraSettings(
        channel_id=1,
        serial="00000000",
        resolution="1920x1080",
        pixel_format="BayerGR8",
        framerate=framerate,
        trigger_interval="60.0",
        auto_white_balance="Off",
        auto_exposure="Off",
        exposure="5000.0",
        auto_gain="Off",
        ptp_enable=ptp_enable,
        ptp_status=ptp_status,
    )


def _check_consistency(data):
    return CameraSettingsViewerWidget._check_consistency(_StubSelf(), data)


EXISTING_COLUMNS = [c for c in SETTING_COLUMNS if c not in ABSOLUTE_CHECK_COLUMNS]


# ---------------------------------------------------------------------------
# _read_ptp_enable
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", ["True", "true", " TRUE ", "1", "On", "on"])
def test_read_ptp_enable_on_variants(raw):
    assert _read_ptp_enable(_PropMap({"PtpEnable": raw})) == "On"


@pytest.mark.parametrize("raw", ["False", "false", " FALSE ", "0", "Off", "off"])
def test_read_ptp_enable_off_variants(raw):
    assert _read_ptp_enable(_PropMap({"PtpEnable": raw})) == "Off"


def test_read_ptp_enable_unexpected_string_is_na():
    assert _read_ptp_enable(_PropMap({"PtpEnable": "Maybe"})) == "N/A"


def test_read_ptp_enable_read_failure_is_na():
    assert _read_ptp_enable(_PropMap({})) == "N/A"


def test_read_ptp_enable_fallback_key():
    prop_map = _PropMap({"GevIEEE1588Enable": "True"})
    assert _read_ptp_enable(prop_map) == "On"


def test_read_ptp_enable_primary_key_wins():
    prop_map = _PropMap({"PtpEnable": "False", "GevIEEE1588Enable": "True"})
    assert _read_ptp_enable(prop_map) == "Off"


# ---------------------------------------------------------------------------
# _read_ptp_status
# ---------------------------------------------------------------------------

def test_read_ptp_status_slave():
    assert _read_ptp_status(_PropMap({"PtpStatus": "Slave"})) == "Slave"


def test_read_ptp_status_trims_whitespace():
    assert _read_ptp_status(_PropMap({"PtpStatus": " Master "})) == "Master"


def test_read_ptp_status_intermediate_kept_raw():
    assert _read_ptp_status(_PropMap({"PtpStatus": "Listening"})) == "Listening"


def test_read_ptp_status_empty_string_is_na():
    assert _read_ptp_status(_PropMap({"PtpStatus": "  "})) == "N/A"


def test_read_ptp_status_read_failure_is_na():
    assert _read_ptp_status(_PropMap({})) == "N/A"


def test_read_ptp_status_fallback_key():
    prop_map = _PropMap({"GevIEEE1588Status": "Slave"})
    assert _read_ptp_status(prop_map) == "Slave"


# ---------------------------------------------------------------------------
# _check_consistency: absolute checks (2+ cameras)
# ---------------------------------------------------------------------------

def test_check_all_on_all_slave_ok():
    data = [_make_settings(), _make_settings()]
    result = _check_consistency(data)
    assert result["ptp_enable"] is True
    assert result["ptp_status"] is True


def test_check_one_camera_ptp_off_ng():
    data = [_make_settings(), _make_settings(ptp_enable="Off")]
    assert _check_consistency(data)["ptp_enable"] is False


def test_check_all_cameras_ptp_off_ng():
    # 全カメラ揃ってOffでも一致判定ではなく絶対値判定でNG
    data = [_make_settings(ptp_enable="Off"), _make_settings(ptp_enable="Off")]
    assert _check_consistency(data)["ptp_enable"] is False


def test_check_one_camera_master_ng():
    data = [_make_settings(), _make_settings(ptp_status="Master")]
    assert _check_consistency(data)["ptp_status"] is False


def test_check_intermediate_status_ng():
    data = [_make_settings(), _make_settings(ptp_status="Listening")]
    assert _check_consistency(data)["ptp_status"] is False


def test_check_na_ng():
    data = [_make_settings(ptp_enable="N/A", ptp_status="N/A"), _make_settings()]
    result = _check_consistency(data)
    assert result["ptp_enable"] is False
    assert result["ptp_status"] is False


# ---------------------------------------------------------------------------
# _check_consistency: single camera (FR-005)
# ---------------------------------------------------------------------------

def test_single_camera_absolute_check_applied():
    data = [_make_settings(ptp_enable="Off", ptp_status="Listening")]
    result = _check_consistency(data)
    assert result["ptp_enable"] is False
    assert result["ptp_status"] is False
    for col in EXISTING_COLUMNS:
        assert result[col] is True


def test_single_camera_ptp_ok():
    result = _check_consistency([_make_settings()])
    assert all(result.values())


# ---------------------------------------------------------------------------
# _check_consistency: regression of existing columns
# ---------------------------------------------------------------------------

def test_existing_column_mismatch_still_ng():
    data = [_make_settings(framerate="60.0"), _make_settings(framerate="30.0")]
    result = _check_consistency(data)
    assert result["framerate"] is False
    assert result["ptp_enable"] is True


def test_result_covers_all_setting_columns():
    result = _check_consistency([_make_settings(), _make_settings()])
    assert set(result.keys()) == set(SETTING_COLUMNS)


# ---------------------------------------------------------------------------
# _fetch_all_camera_settings: failed_count (FR-008)
# ---------------------------------------------------------------------------

class _FetchStub:
    """Stub self for _fetch_all_camera_settings with scripted results."""

    def __init__(self, per_entry_results):
        self._per_entry_results = per_entry_results

        class _Registry:
            def __init__(self, n):
                self._n = n

            def list_channels(self):
                return list(range(self._n))

        self._registry = _Registry(len(per_entry_results))

    def _fetch_single_camera(self, entry):
        return self._per_entry_results[entry]


def _fetch_all(per_entry_results):
    return CameraSettingsViewerWidget._fetch_all_camera_settings(
        _FetchStub(per_entry_results)
    )


def test_fetch_all_success_no_failures():
    ok = _make_settings()
    results, failed = _fetch_all([ok, ok])
    assert len(results) == 2
    assert failed == 0


def test_fetch_partial_failure_counted():
    ok = _make_settings()
    results, failed = _fetch_all([ok, None])
    assert len(results) == 1
    assert failed == 1


def test_fetch_all_failed_counted():
    results, failed = _fetch_all([None, None])
    assert results == []
    assert failed == 2


def test_fetch_no_channels():
    results, failed = _fetch_all([])
    assert results == []
    assert failed == 0


# ---------------------------------------------------------------------------
# Constants / dataclass integrity
# ---------------------------------------------------------------------------

def test_columns_length_matches_setting_columns():
    assert len(COLUMNS) == len(SETTING_COLUMNS) + 1


def test_ptp_column_positions():
    assert COLUMNS[9] == "PTP"
    assert COLUMNS[10] == "PTP Status"
    assert SETTING_COLUMNS[8] == "ptp_enable"
    assert SETTING_COLUMNS[9] == "ptp_status"


def test_absolute_check_expected_values():
    assert ABSOLUTE_CHECK_COLUMNS == {"ptp_enable": "On", "ptp_status": "Slave"}


def test_camera_settings_fields_match_setting_columns():
    field_names = [f.name for f in dataclasses.fields(CameraSettings)]
    assert field_names[2:] == SETTING_COLUMNS
