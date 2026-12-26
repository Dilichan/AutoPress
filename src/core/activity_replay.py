import json
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import groupby
from math import ceil

from src.core.activity import CLICK, KEYS, MONITORS, SCROLL
from src.core.monitor_geometry import MonitorGeometry
from src.core.screen_bounds import ScreenBounds


@dataclass(frozen=True, slots=True)
class HistoryEvent:
    recorded_ms: int
    kind: int
    x: int = 0
    y: int = 0
    amount: int = 0
    label: str = ""


@dataclass(frozen=True, slots=True)
class DesktopPoint:
    x: int
    y: int
    recorded_monitor: ScreenBounds | None = None

    def on_screen(self, screen: MonitorGeometry) -> tuple[float, float] | None:
        bounds = self.recorded_monitor
        if bounds is not None:
            if (bounds.left, bounds.top) != (screen.x, screen.y):
                return None
            return (
                (self.x - bounds.left) * screen.logical_width / bounds.width,
                (self.y - bounds.top) * screen.logical_height / bounds.height,
            )
        point = (self.x, self.y)
        return screen.to_local(point) if screen.contains(point) else None


@dataclass(frozen=True, slots=True)
class ReplayFrame:
    recorded_ms: int
    start: DesktopPoint | None
    cursor: DesktopPoint | None
    click: DesktopPoint | None
    scroll: DesktopPoint | None
    scroll_amount: int
    keys: int


@dataclass(frozen=True, slots=True)
class ActivityClip:
    frames: tuple[ReplayFrame, ...]
    seconds: float


def monitor_bounds(label: str) -> tuple[ScreenBounds, ...]:
    try:
        values = json.loads(label)
    except (TypeError, ValueError):
        return ()
    if not isinstance(values, list):
        return ()
    return tuple(
        ScreenBounds(*value) for value in values[:64]
        if isinstance(value, list) and len(value) == 4
        and all(type(part) is int for part in value) and value[2] > 0 and value[3] > 0
    )


def prepare_activity_clip(events: Iterable[HistoryEvent]) -> ActivityClip:
    """Keep representative movement and effects per active second, skipping empty intervals."""
    monitors: tuple[ScreenBounds, ...] = ()
    samples: list[ReplayFrame] = []
    for _, group in groupby(events, key=lambda event: event.recorded_ms // 1000):
        start = cursor = click = scroll = None
        scroll_amount = keys = 0
        recorded_ms = 0
        for event in group:
            if event.kind == MONITORS:
                monitors = monitor_bounds(event.label)
                continue
            recorded_ms = event.recorded_ms
            if event.kind == KEYS:
                keys += event.amount
                continue
            monitor = next(
                (bounds for bounds in monitors if bounds.contains(event.x, event.y)), None,
            )
            cursor = DesktopPoint(event.x, event.y, monitor)
            start = start or cursor
            if event.kind == CLICK:
                click = cursor
            elif event.kind == SCROLL:
                scroll = cursor
                scroll_amount = event.amount
        if cursor is not None or keys:
            samples.append(ReplayFrame(
                recorded_ms, start, cursor, click, scroll, scroll_amount, keys,
            ))

    if not samples:
        return ActivityClip((), 0)

    # More recorded activity gets a longer preview, up to 45 seconds.
    seconds = min(45.0, max(4.0, len(samples) / 90.0))
    size = len(samples)
    count = min(size, ceil(seconds * 30))
    frames = tuple(
        merge_replay_frames(samples[index * size // count:(index + 1) * size // count])
        for index in range(count)
    )
    return ActivityClip(frames, seconds)


def merge_replay_frames(frames: list[ReplayFrame]) -> ReplayFrame:
    if len(frames) == 1:
        return frames[0]
    motion = next((frame for frame in reversed(frames) if frame.cursor is not None), None)
    last_scroll = next((frame for frame in reversed(frames) if frame.scroll is not None), None)
    return ReplayFrame(
        frames[-1].recorded_ms,
        motion.start if motion else None,
        motion.cursor if motion else None,
        next((frame.click for frame in reversed(frames) if frame.click is not None), None),
        last_scroll.scroll if last_scroll else None,
        last_scroll.scroll_amount if last_scroll else 0,
        sum(frame.keys for frame in frames),
    )
