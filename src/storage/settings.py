from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.hardware_metrics import HardwareMetric


class OverlaySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opacity: float = Field(default=0.85, ge=0.2, le=1.0)
    x: int | None = None
    y: int | None = None
    monitor: str | None = None
    hints_visible: bool = False
    visible: bool = True


class KeyTimerSettings(BaseModel):
    hours: int = Field(default=0, ge=0, le=999)
    minutes: int = Field(default=1, ge=0, le=59)
    seconds: int = Field(default=60, ge=0, le=99_999_999)
    seconds_only: bool = False
    key: str = "Enter"
    hide_on_start: bool = True


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    overlay: OverlaySettings = Field(default_factory=OverlaySettings)
    selected_macro: str | None = None
    repeat_playback: bool = True
    position_variation_px: int = Field(default=5, ge=0, le=100)
    time_variation_percent: float = Field(default=0.3, ge=0, le=100)
    scenario_visible: bool = False
    auto_check_updates: bool = True
    key_timer: KeyTimerSettings = Field(default_factory=KeyTimerSettings)
    fps_monitor_enabled: bool = True
    hardware_metrics: list[HardwareMetric] = Field(default_factory=list)
    hardware_interval_seconds: float = Field(default=1, ge=0.5, le=10, multiple_of=0.5)

    @model_validator(mode="before")
    @classmethod
    def discard_retired_activity_settings(cls, values: object) -> object:
        if isinstance(values, dict) and "activity" in values:
            values = dict(values)
            values.pop("activity")
        return values

    @field_validator("hardware_metrics")
    @classmethod
    def unique_hardware_metrics(cls, metrics: list[HardwareMetric]) -> list[HardwareMetric]:
        return list(dict.fromkeys(metrics))


class SettingsStorage:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> AppSettings:
        if not self.path.exists():
            settings = AppSettings()
            self.save(settings)
            return settings

        return AppSettings.model_validate_json(self.path.read_text(encoding="utf-8"))

    def save(self, settings: AppSettings) -> None:
        save_settings(self.path, settings)


class InstallationPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    offer_installation: bool = True


class InstallationPreferencesStorage:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> InstallationPreferences:
        try:
            data = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return InstallationPreferences()
        return InstallationPreferences.model_validate_json(data)

    def save(self, preferences: InstallationPreferences) -> None:
        save_settings(self.path, preferences)


def save_settings(path: Path, settings: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    temporary.replace(path)
