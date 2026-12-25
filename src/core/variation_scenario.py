from random import Random
from secrets import randbits

from src.core.events import (
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)
from src.core.playback_parameters import PlaybackParameters
from src.core.screen_bounds import ScreenBounds


def build_variation_scenario(
    original: Macro,
    parameters: PlaybackParameters,
    bounds: ScreenBounds,
    seed: int,
) -> Macro:
    rng = Random(seed)
    data = original.model_dump()

    previous = 0.0
    elapsed = 0.0

    for event, target in zip(
        original.events, data["events"], strict=True
    ):
        interval = event.time - previous
        elapsed += interval * (
            1.0 + rng.uniform(
                -parameters.time_ratio,
                parameters.time_ratio,
            )
        )
        target["time"] = elapsed
        previous = event.time

        if isinstance(
            event,
            (MouseMoveEvent, MouseButtonEvent, MouseWheelEvent),
        ):
            if not bounds.contains(event.x, event.y):
                raise ValueError("Original position outside screen")

            limit = parameters.position_px

            x, y = bounds.clamp(
                event.x + rng.randint(-limit, limit),
                event.y + rng.randint(-limit, limit),
            )

            target["x"] = x
            target["y"] = y

    tail = original.duration - previous
    data["duration"] = elapsed + tail * (
        1.0 + rng.uniform(
            -parameters.time_ratio,
            parameters.time_ratio,
        )
    )

    return Macro.model_validate(data)


def generate_variation_seed() -> int:
    return randbits(128)
