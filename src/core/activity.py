from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.backends.desktop_context import Foreground

MOVE, CLICK, SCROLL, KEYS, ACTIVE, MONITORS, FOCUS = range(7)
IDLE_SECONDS = 60
HISTORY_WINDOW_MS = 24 * 60 * 60 * 1000


@dataclass(frozen=True, slots=True)
class ActivityRow:
    day: str
    moment: int
    kind: int
    x: int = 0
    y: int = 0
    amount: int = 0
    label: str = ""
    recorded_ms: int | None = None


class ActivityCapture:
    """Short-lived buffer of coarse observations, with no key identity or title."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._focus: Foreground | None = None
        self._last_input = -float("inf")
        self._last_move = -float("inf")
        self._keys = 0
        self._pending: list[tuple[float, int, int, int, int, str]] = []
        self._previous: tuple[datetime, float] | None = None

    def input(
        self, window: int, kind: int, x: int = 0, y: int = 0,
        amount: int = 0, label: str = "",
    ) -> None:
        now = monotonic()
        with self._lock:
            if self._focus is None or window != self._focus.window:
                return
            self._last_input = now
            if kind == KEYS:
                self._keys = min(self._keys + 1, 65_535)
            elif len(self._pending) < 512:
                if kind == MOVE:
                    if now - self._last_move < 0.05:
                        return
                    self._last_move = now
                self._pending.append((now, kind, x, y, amount, label))

    def sample(
        self,
        focus: Foreground | None,
        wall: datetime,
        tick: float,
    ) -> list[ActivityRow]:
        with self._lock:
            previous, old = self._previous, self._focus
            self._previous, self._focus = (wall, tick), focus
            data, self._pending = self._pending, []
            keys, self._keys = self._keys, 0
            last_input = self._last_input
            if focus != old:
                self._last_input = -float("inf")
        switches = (
            [
                ActivityRow(
                    wall.date().isoformat(),
                    local_millis(wall),
                    FOCUS,
                    amount=1,
                    label=focus.executable,
                    recorded_ms=epoch_millis(wall),
                )
            ]
            if focus is not None and focus != old
            else []
        )
        if old is None or previous is None:
            return switches
        past, then = previous
        elapsed = tick - then
        if not 0 <= elapsed <= 2 or abs(wall.timestamp() - past.timestamp() - elapsed) > 1:
            return switches
        moment = local_millis(past)
        day = past.date().isoformat()
        recorded_at = epoch_millis(past)
        rows = []
        for step, kind, x, y, amount, label in data:
            offset = max(0, int((step - then) * 1000))
            rows.append(ActivityRow(
                day, min(HISTORY_WINDOW_MS - 1, moment + offset), kind, x, y, amount, label,
                recorded_ms=recorded_at + offset,
            ))
        if keys:
            rows.append(ActivityRow(day, moment, KEYS, amount=keys, recorded_ms=recorded_at))
        active = round(1000 * max(0, min(elapsed, last_input + IDLE_SECONDS - then)))
        if active:
            first = min(active, HISTORY_WINDOW_MS - moment)
            rows.append(ActivityRow(
                day, moment, ACTIVE, amount=first, label=old.executable, recorded_ms=recorded_at,
            ))
            if active > first and focus == old:
                rows.append(
                    ActivityRow(
                        wall.date().isoformat(),
                        0,
                        ACTIVE,
                        amount=active - first,
                        label=old.executable,
                        recorded_ms=recorded_at + first,
                    )
                )
        return rows + switches

    def pause(self) -> None:
        with self._lock:
            self._focus = None
            self._previous = None
            self._keys = 0
            self._pending.clear()
            self._last_input = -float("inf")


def local_millis(wall: datetime) -> int:
    return ((wall.hour * 60 + wall.minute) * 60 + wall.second) * 1000 + wall.microsecond // 1000


def epoch_millis(wall: datetime) -> int:
    return round(wall.timestamp() * 1000)
