from dataclasses import replace

import pytest

from src.rendering.protocol import MAX_POINTS, LocalRenderRequest, RenderRequest, encode_request


def request() -> RenderRequest:
    return RenderRequest(
        request_id=1,
        width=1280,
        height=720,
        pixel_ratio=1.0,
        points=((100.0, 100.0), (1100.0, 100.0)),
    )


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5, 1.75, 2.0])
def test_physical_dimensions(ratio: float) -> None:
    result = replace(request(), pixel_ratio=ratio)

    assert result.physical_width == round(1280 * ratio)
    assert result.physical_height == round(720 * ratio)


@pytest.mark.parametrize("ratio", [0.0, -1.0, 9.0, float("nan"), float("inf")])
def test_invalid_ratio(ratio: float) -> None:
    with pytest.raises(ValueError):
        replace(request(), pixel_ratio=ratio)


@pytest.mark.parametrize("size", [0, -1, 16385])
def test_invalid_dimensions(size: int) -> None:
    with pytest.raises(ValueError):
        replace(request(), width=size)

    with pytest.raises(ValueError):
        replace(request(), height=size)


def test_framebuffer_limit() -> None:
    with pytest.raises(ValueError):
        replace(request(), width=16384, height=16384)


def test_negative_request_id() -> None:
    with pytest.raises(ValueError):
        replace(request(), request_id=-1)


def test_empty_trajectory() -> None:
    assert replace(request(), points=()).points == ()


def test_negative_coordinates() -> None:
    points = ((-100.0, -200.0), (500.0, 600.0))
    assert replace(request(), points=points).points == points


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 1e20])
def test_invalid_coordinates(value: float) -> None:
    with pytest.raises(ValueError):
        replace(request(), points=((value, 0.0),))


def test_point_limit() -> None:
    with pytest.raises(ValueError):
        replace(request(), points=((0.0, 0.0),) * 1_000_001)


def test_local_request_cannot_exceed_wire_limit() -> None:
    local_request = LocalRenderRequest(1, 32, 32, 1.0, ((0.0, 0.0),) * (MAX_POINTS + 1))

    with pytest.raises(ValueError, match="Too many points"):
        encode_request(local_request)
