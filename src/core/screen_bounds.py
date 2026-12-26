from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScreenBounds:
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Invalid screen dimensions")

    @property
    def right(self) -> int:
        return self.left + self.width - 1

    @property
    def bottom(self) -> int:
        return self.top + self.height - 1

    def contains(self, x: int, y: int) -> bool:
        return (
            self.left <= x <= self.right
            and self.top <= y <= self.bottom
        )

    def clamp(self, x: int, y: int) -> tuple[int, int]:
        return (
            max(self.left, min(self.right, x)),
            max(self.top, min(self.bottom, y)),
        )
