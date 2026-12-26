from pathlib import Path

from src.storage.settings import AppSettings, InstallationPreferencesStorage, SettingsStorage


def test_install_offer_preference_is_shared_without_rewriting_settings(tmp_path: Path) -> None:
    settings = SettingsStorage(tmp_path / "settings.json")
    settings.save(AppSettings(repeat_playback=False))
    original = settings.path.read_bytes()
    path = tmp_path / "installation.json"

    assert InstallationPreferencesStorage(path).load().offer_installation
    store = InstallationPreferencesStorage(path)
    preferences = store.load()
    preferences.offer_installation = False
    store.save(preferences)
    assert not InstallationPreferencesStorage(path).load().offer_installation

    preferences.offer_installation = True
    store.save(preferences)
    assert InstallationPreferencesStorage(path).load().offer_installation
    assert settings.path.read_bytes() == original
