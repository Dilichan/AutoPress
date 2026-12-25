import pytest

from src.core.playback_parameters import PlaybackParameters


def test_default_parameters() -> None:
    parameters = PlaybackParameters()

    assert parameters.position_px == 5
    assert parameters.time_percent == 0.3
    assert parameters.time_ratio == pytest.approx(0.003)


def test_zero_parameters() -> None:
    parameters = PlaybackParameters(0, 0)

    assert parameters.position_px == 0
    assert parameters.time_ratio == 0


@pytest.mark.parametrize(
    ("position", "timing"),
    [
        (-1, 0.3),
        (101, 0.3),
        (5, -0.1),
        (5, 101),
        (5, float("nan")),
        (5, float("inf")),
    ],
)
def test_invalid_parameters(position: int, timing: float) -> None:
    with pytest.raises(ValueError):
        PlaybackParameters(position, timing)
