import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.storage.settings import (
    AppSettings,
    OverlaySettings,
    SettingsStorage,
)


def test_default_settings(tmp_path: Path) -> None:
    storage = SettingsStorage(tmp_path / "settings.json")
    settings = storage.load()

    assert settings.overlay.opacity == 0.85
    assert not settings.overlay.hints_visible
    assert settings.repeat_playback


def test_settings_roundtrip(tmp_path: Path) -> None:
    storage = SettingsStorage(tmp_path / "settings.json")

    settings = AppSettings(
        overlay=OverlaySettings(
            opacity=0.5,
            x=-1200,
            y=100,
            monitor="DISPLAY2",
            hints_visible=False,
        )
    )

    storage.save(settings)

    assert storage.load() == settings


def test_invalid_opacity() -> None:
    with pytest.raises(ValidationError):
        OverlaySettings(opacity=1.5)


def test_negative_monitor_coordinates() -> None:
    settings = OverlaySettings(x=-1920, y=-1080)

    assert settings.x == -1920
    assert settings.y == -1080



def test_variation_defaults() -> None:
    settings = AppSettings()

    assert settings.position_variation_px == 5
    assert settings.time_variation_percent == 0.3


def test_variation_settings_roundtrip(tmp_path: Path) -> None:
    storage = SettingsStorage(tmp_path / "settings.json")

    settings = AppSettings(
        position_variation_px=3,
        time_variation_percent=0.2,
    )

    storage.save(settings)

    assert storage.load() == settings


def test_zero_variation() -> None:
    settings = AppSettings(
        position_variation_px=0,
        time_variation_percent=0,
    )

    assert settings.position_variation_px == 0
    assert settings.time_variation_percent == 0


@pytest.mark.parametrize("value", [-1, -5])
def test_invalid_position_variation(value: int) -> None:
    with pytest.raises(ValidationError):
        AppSettings(position_variation_px=value)


@pytest.mark.parametrize("value", [-0.1, 101])
def test_invalid_time_variation(value: float) -> None:
    with pytest.raises(ValidationError):
        AppSettings(time_variation_percent=value)


def test_legacy_settings_variation_defaults() -> None:
    settings = AppSettings.model_validate_json('{"schema_version": 1}')

    assert settings.position_variation_px == 5
    assert settings.time_variation_percent == 0.3


def test_settings_from_activity_history_build_preserve_other_preferences(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "schema_version": 1,
        "overlay": {"opacity": 0.6},
        "selected_macro": "saved",
        "fps_monitor_enabled": False,
        "activity": {"enabled": True, "paused": False, "exclusions": ["private.exe"]},
    }), encoding="utf-8")

    storage = SettingsStorage(path)
    settings = storage.load()
    assert settings.overlay.opacity == 0.6
    assert settings.selected_macro == "saved"
    assert not settings.fps_monitor_enabled

    storage.save(settings)
    assert "activity" not in json.loads(path.read_text(encoding="utf-8"))
    assert storage.load() == settings
