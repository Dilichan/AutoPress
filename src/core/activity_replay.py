import json
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import groupby

from src.core.activity import ACTIVE, CLICK, FOCUS, KEYS, MONITORS, SCROLL
from src.core.monitor_geometry import MonitorGeometry
from src.core.screen_bounds import ScreenBounds

REPLAY_SPEED = 1.25
ACTION_DISPLAY_SECONDS = 2.4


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
    clicks: tuple[tuple[DesktopPoint, str], ...]
    scroll: DesktopPoint | None
    scroll_amount: int
    keys: int
    scroll_axis: str
    application: str


@dataclass(frozen=True, slots=True)
class ActivityClip:
    frames: tuple[ReplayFrame, ...]
    starts: tuple[float, ...]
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
    """Pace occupied seconds without making the user watch idle intervals."""
    monitors: tuple[ScreenBounds, ...] = ()
    samples: list[ReplayFrame] = []
    application = ""

    def group_key(event: HistoryEvent) -> tuple[int, str]:
        nonlocal application
        if event.kind in (ACTIVE, FOCUS):
            application = event.label
        return event.recorded_ms // 1000, application

    for (_, app), group in groupby(events, key=group_key):
        start = cursor = scroll = None
        clicks: list[tuple[DesktopPoint, str]] = []
        scroll_amount = keys = 0
        scroll_axis = ""
        recorded_ms = 0
        for event in group:
            if event.kind == MONITORS:
                monitors = monitor_bounds(event.label)
                continue
            if event.kind in (ACTIVE, FOCUS):
                continue
            if cursor is None and not keys:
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
                clicks.append((cursor, event.label))
            elif event.kind == SCROLL:
                scroll = cursor
                scroll_amount = event.amount
                scroll_axis = event.label
        if cursor is not None or keys:
            samples.append(ReplayFrame(
                recorded_ms, start, cursor, tuple(clicks), scroll, scroll_amount, keys,
                scroll_axis, app,
            ))

    if not samples:
        return ActivityClip((), (), 0)

    starts: list[float] = []
    elapsed = 0.0
    previous = samples[0].recorded_ms
    for frame in samples:
        recorded_gap = (frame.recorded_ms - previous) / 1000
        elapsed += min(recorded_gap, 1.0) / REPLAY_SPEED
        starts.append(elapsed)
        previous = frame.recorded_ms
    return ActivityClip(tuple(samples), tuple(starts), elapsed + ACTION_DISPLAY_SECONDS)
