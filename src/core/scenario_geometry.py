from dataclasses import dataclass

from src.core.scenario import Point


@dataclass(frozen=True, slots=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def intersects(self, other: "Rect", gap: int = 0) -> bool:
        return (
            self.x < other.right + gap
            and self.right + gap > other.x
            and self.y < other.bottom + gap
            and self.bottom + gap > other.y
        )

    def contains(self, other: "Rect") -> bool:
        return (
            other.x >= self.x
            and other.y >= self.y
            and other.right <= self.right
            and other.bottom <= self.bottom
        )


def place_label(
    anchor: Point,
    width: int,
    height: int,
    bounds: Rect,
    occupied: list[Rect],
    gap: int = 12,
) -> Rect | None:
    if width <= 0 or height <= 0 or gap < 0:
        raise ValueError("Invalid label dimensions")

    if width > bounds.width or height > bounds.height:
        return None

    ax, ay = anchor

    def candidate(x: int, y: int) -> Rect:
        return Rect(
            x=max(bounds.x, min(x, bounds.right - width)),
            y=max(bounds.y, min(y, bounds.bottom - height)),
            width=width,
            height=height,
        )

    def available(rect: Rect) -> bool:
        return bounds.contains(rect) and not any(rect.intersects(other, gap) for other in occupied)

    positions = [
        (ax + gap, ay + gap),
        (ax - width - gap, ay + gap),
        (ax + gap, ay - height - gap),
        (ax - width - gap, ay - height - gap),
    ]

    for x, y in positions:
        rect = candidate(x, y)

        if available(rect):
            return rect

    candidates: list[Rect] = []

    xs = range(bounds.x, bounds.right - width + 1, width + gap)
    ys = range(bounds.y, bounds.bottom - height + 1, height + gap)

    for y in ys:
        for x in xs:
            rect = candidate(x, y)

            if available(rect):
                candidates.append(rect)

    return min(
        candidates,
        key=lambda r: (r.x + r.width / 2 - ax) ** 2 + (r.y + r.height / 2 - ay) ** 2,
        default=None,
    )
