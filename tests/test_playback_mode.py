from src.core.playback_mode import PlaybackMode


def test_playback_modes() -> None:
    assert PlaybackMode.EXACT.value == "exact"
    assert PlaybackMode.VARIATION.value == "variation"


def test_playback_mode_labels() -> None:
    assert PlaybackMode.EXACT.label == "Точное воспроизведение"
    assert PlaybackMode.VARIATION.label == "Воспроизведение с вариативностью"
