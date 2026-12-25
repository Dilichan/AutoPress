from src.core.events import (
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)
from src.core.playback_parameters import PlaybackParameters
from src.core.screen_bounds import ScreenBounds


def build_test_scenario(
    original: Macro,
    parameters: PlaybackParameters,
    bounds: ScreenBounds,
    direction: int = 1,
) -> Macro:
    if direction not in (-1, 1):
        raise ValueError("Invalid test direction")

    data = original.model_dump()
    scale = 1.0 + direction * parameters.time_ratio

    for event, target in zip(
        original.events, data["events"], strict=True
    ):
        target["time"] = event.time * scale

        if isinstance(
            event,
            (MouseMoveEvent, MouseButtonEvent, MouseWheelEvent),
        ):
            if not bounds.contains(event.x, event.y):
                raise ValueError("Original position outside screen")

            x, y = bounds.clamp(
                event.x + direction * parameters.position_px,
                event.y + direction * parameters.position_px,
            )
            target["x"] = x
            target["y"] = y

    data["duration"] = original.duration * scale

    return Macro.model_validate(data)
