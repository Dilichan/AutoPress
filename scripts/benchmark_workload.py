from typing import Literal

from src.core.events import (
    InputEvent,
    KeyboardEvent,
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)
from src.core.playback_parameters import PlaybackParameters
from src.core.scenario import Scenario
from src.core.screen_bounds import ScreenBounds

POSITION_EVENTS = (MouseMoveEvent, MouseButtonEvent, MouseWheelEvent)


def create_macro(
    scenario: Scenario,
    points: int,
) -> Macro:
    events: list[InputEvent] = []
    actions = {action.event_index: action for action in scenario.actions}

    for index in range(points):
        timestamp = index * 0.001

        if scenario.trajectory:
            x, y = scenario.trajectory[index]
            events.append(
                MouseMoveEvent(time=timestamp, x=x, y=y)
            )

        action = actions.get(index)

        if action is None:
            continue

        label = action.label
        timestamp += 0.0001

        if label in ("LMB", "RMB"):
            assert action.position is not None
            x, y = action.position
            button: Literal["left", "right"] = "left" if label == "LMB" else "right"

            events.extend([
                MouseButtonEvent(
                    time=timestamp,
                    x=x, y=y,
                    button=button,
                    pressed=True,
                ),
                MouseButtonEvent(
                    time=timestamp + 0.0004,
                    x=x, y=y,
                    button=button,
                    pressed=False,
                ),
            ])
            continue

        if label == "WheelUp":
            assert action.position is not None
            x, y = action.position

            events.append(
                MouseWheelEvent(
                    time=timestamp,
                    x=x, y=y,
                    delta=120,
                )
            )
            continue

        ctrl = label.startswith("Ctrl+")
        key = label.removeprefix("Ctrl+")

        vk = {
            "Enter": 13,
            "Tab": 9,
        }.get(key)

        if vk is None:
            vk = ord(key)

        if ctrl:
            events.append(
                KeyboardEvent(
                    time=timestamp,
                    vk=0xA2, scan=29,
                    pressed=True,
                )
            )
            timestamp += 0.0001

        events.extend([
            KeyboardEvent(
                time=timestamp,
                vk=vk, scan=0,
                pressed=True,
            ),
            KeyboardEvent(
                time=timestamp + 0.0002,
                vk=vk, scan=0,
                pressed=False,
            ),
        ])

        if ctrl:
            events.append(
                KeyboardEvent(
                    time=timestamp + 0.0003,
                    vk=0xA2, scan=29,
                    pressed=False,
                )
            )

    return Macro(
        duration=scenario.duration,
        events=events,
    )


def validate_variation(
    original: Macro,
    actual: Macro,
    parameters: PlaybackParameters,
    bounds: ScreenBounds,
) -> None:
    if len(original.events) != len(actual.events):
        raise RuntimeError("Event count changed")

    previous_before = 0.0
    previous_after = 0.0

    for before, after in zip(
        original.events, actual.events, strict=True
    ):
        if type(before) is not type(after):
            raise RuntimeError("Event type changed")

        if before.model_dump(
            exclude={"time", "x", "y"}
        ) != after.model_dump(
            exclude={"time", "x", "y"}
        ):
            raise RuntimeError("Event payload changed")

        interval = before.time - previous_before
        actual_interval = after.time - previous_after

        if abs(actual_interval - interval) > (
            interval * parameters.time_ratio + 1e-8
        ):
            raise RuntimeError("Interval tolerance exceeded")

        if isinstance(before, POSITION_EVENTS) and isinstance(
            after, POSITION_EVENTS
        ):
            x, y = bounds.clamp(before.x, before.y)

            if not bounds.contains(after.x, after.y):
                raise RuntimeError("Position outside screen")

            if max(
                abs(after.x - x),
                abs(after.y - y),
            ) > parameters.position_px:
                raise RuntimeError("Position tolerance exceeded")

        previous_before = before.time
        previous_after = after.time

    tail = original.duration - previous_before
    actual_tail = actual.duration - previous_after

    if abs(actual_tail - tail) > (
        tail * parameters.time_ratio + 1e-8
    ):
        raise RuntimeError("Tail tolerance exceeded")
