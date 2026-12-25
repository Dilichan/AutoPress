from dataclasses import dataclass

from src.core.events import (
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)

POSITION_EVENTS = (MouseMoveEvent, MouseButtonEvent, MouseWheelEvent)


@dataclass(frozen=True, slots=True)
class PlaybackDiagnostics:
    changed_events: int
    total_events: int
    max_position_delta_px: int
    max_time_delta_ms: float
    duration_delta_ms: float


def compare_macros(
    original: Macro,
    actual: Macro,
) -> PlaybackDiagnostics:
    if len(original.events) != len(actual.events):
        raise ValueError("Event count mismatch")

    changed = 0
    position_delta = 0
    time_delta = 0.0

    for before, after in zip(original.events, actual.events, strict=True):
        if type(before) is not type(after):
            raise ValueError("Event type mismatch")

        if before != after:
            changed += 1

        time_delta = max(time_delta, abs(after.time - before.time))

        if isinstance(before, POSITION_EVENTS) and isinstance(after, POSITION_EVENTS):
            position_delta = max(
                position_delta,
                abs(after.x - before.x),
                abs(after.y - before.y),
            )

    return PlaybackDiagnostics(
        changed_events=changed,
        total_events=len(original.events),
        max_position_delta_px=position_delta,
        max_time_delta_ms=time_delta * 1000,
        duration_delta_ms=(actual.duration - original.duration) * 1000,
    )
