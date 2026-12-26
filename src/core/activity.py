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


@dataclass(frozen=True, slots=True)
class ActivityRow:
    day: str
    moment: int
    kind: int
    x: int = 0
    y: int = 0
    amount: int = 0
    label: str = ""


class ActivityCapture:
    """Short-lived buffer of coarse observations, with no key identity or title."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._focus: Foreground | None = None
        self._last_input = -float("inf")
        self._last_move = -float("inf")
        self._keys = 0
        self._pending: list[tuple[float, int, int, int, int]] = []
        self._previous: tuple[datetime, float] | None = None

    def input(self, window: int, kind: int, x: int = 0, y: int = 0, amount: int = 0) -> None:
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
                self._pending.append((now, kind, x, y, amount))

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
        rows = [
            ActivityRow(
                day, min(86_399_999, moment + max(0, int((step - then) * 1000))), kind, x, y, amount
            )
            for step, kind, x, y, amount in data
        ]
        if keys:
            rows.append(ActivityRow(day, moment, KEYS, amount=keys))
        active = round(1000 * max(0, min(elapsed, last_input + IDLE_SECONDS - then)))
        if active:
            first = min(active, 86_400_000 - moment)
            rows.append(ActivityRow(day, moment, ACTIVE, amount=first, label=old.executable))
            if active > first and focus == old:
                rows.append(
                    ActivityRow(
                        wall.date().isoformat(),
                        0,
                        ACTIVE,
                        amount=active - first,
                        label=old.executable,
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
