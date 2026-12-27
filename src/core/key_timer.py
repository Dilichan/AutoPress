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
    active: bool = False
    deadline: float = 0
    last_tick: float = 0
    key: int = 0

    def start(self, seconds: int, key: int, now: float) -> None:
        if self.active or not 0 < seconds <= 99_999_999 or key not in KEYS.values():
            raise ValueError("Invalid timer configuration")
        self.active, self.key = True, key
        self.deadline, self.last_tick = now + seconds, now

    def cancel(self) -> None:
        self.active = False

    def tick(self, now: float, *, safe: bool) -> tuple[int, str]:
        if not self.active:
            return 0, "idle"
        if not safe or not 0 <= now - self.last_tick <= 2:
            self.cancel()
            return 0, "cancelled"
        self.last_tick = now
        remaining = ceil(self.deadline - now)
        if remaining > 0:
            return remaining, "running"
        self.cancel()
        return 0, "ready"
