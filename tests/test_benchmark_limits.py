import pytest

from scripts.benchmark_limits import (
    calculate_timeout,
)
from scripts.benchmark_scenario import PROFILES


@pytest.mark.parametrize("profile", PROFILES)
def test_profile_timeouts(profile: str) -> None:
    points, _, _, cycles = PROFILES[profile]
    duration = points * 0.001 * cycles

    render = calculate_timeout(
        profile, "render", duration
    )
    playback = calculate_timeout(
        profile, "playback", duration
    )
    combined = calculate_timeout(
        profile, "combined", duration
    )

    assert render > 0
    assert playback > duration
    assert combined == playback + render


def test_negative_duration() -> None:
    with pytest.raises(ValueError):
        calculate_timeout("quick", "playback", -1)
