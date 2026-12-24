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

