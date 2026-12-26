from collections.abc import Hashable
from dataclasses import dataclass
from math import ceil

KEYS = {
    "Enter": 0x0D, "Space": 0x20, "Tab": 0x09, "Esc": 0x1B,
    "←": 0x25, "↑": 0x26, "→": 0x27, "↓": 0x28,
    "Backspace": 0x08, "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23,
    "Page Up": 0x21, "Page Down": 0x22,
    **{f"F{i}": 0x6F + i for i in range(1, 25)},
    **{chr(i): i for i in range(0x30, 0x3A)},
    **{chr(i): i for i in range(0x41, 0x5B)},
}


def format_countdown(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


@dataclass(slots=True)
class KeyTimer:
    target: Hashable | None = None
    deadline: float = 0
    last_tick: float = 0
    key: int = 0

    def start(self, seconds: int, key: int, target: Hashable, now: float) -> None:
        if self.target is not None or not 0 < seconds <= 99_999_999 or key not in KEYS.values():
            raise ValueError("Invalid timer configuration")
        self.target, self.key = target, key
        self.deadline, self.last_tick = now + seconds, now

    def cancel(self) -> None:
        self.target = None

    def tick(
        self, now: float, foreground: Hashable | None, *, own_window: bool, safe: bool,
    ) -> tuple[int, str]:
        if self.target is None:
            return 0, "idle"
        target = self.target
        if (not safe or not 0 <= now - self.last_tick <= 2
                or (not own_window and foreground != target)):
            self.cancel()
            return 0, "cancelled"
        self.last_tick = now
        remaining = ceil(self.deadline - now)
        if remaining > 0:
            return remaining, "running"
        self.cancel()
        return 0, "ready" if foreground == target and not own_window else "cancelled"
