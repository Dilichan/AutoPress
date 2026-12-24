import pytest
from pydantic import ValidationError

from src.core.events import Macro, MouseMoveEvent


def test_negative_event_time() -> None:
    with pytest.raises(ValidationError):
        MouseMoveEvent(time=-1, x=100, y=200)


def test_negative_duration() -> None:
    with pytest.raises(ValidationError):
        Macro(duration=-1)


def test_invalid_event_type() -> None:
    with pytest.raises(ValidationError):
        Macro.model_validate({
            "duration": 1,
            "events": [{"type": "unknown", "time": 0}],
        })


def test_infinite_duration() -> None:
    with pytest.raises(ValidationError):
        Macro(duration=float("inf"))


def test_infinite_event_time() -> None:
    with pytest.raises(ValidationError):
        MouseMoveEvent(time=float("inf"), x=100, y=200)


def test_event_exceeds_duration() -> None:
    with pytest.raises(ValidationError):
        Macro(
            duration=1,
            events=[MouseMoveEvent(time=2, x=100, y=200)],
        )


def test_invalid_event_order() -> None:
    with pytest.raises(ValidationError):
        Macro(
            duration=3,
            events=[
                MouseMoveEvent(time=2, x=100, y=200),
                MouseMoveEvent(time=1, x=300, y=400),
            ],
        )
