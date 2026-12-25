from __future__ import annotations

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

    def intersects(self, other: Rect, gap: int = 0) -> bool:
        return (
            self.x < other.right + gap
            and self.right + gap > other.x
            and self.y < other.bottom + gap
            and self.bottom + gap > other.y
        )

    def contains(self, other: Rect) -> bool:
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


def segment_intersects_rect(
    first: Point,
    second: Point,
    rect: Rect,
    padding: int = 6,
) -> bool:
    left = rect.x - padding
    right = rect.right + padding
    top = rect.y - padding
    bottom = rect.bottom + padding

    x1, y1 = first
    x2, y2 = second

    dx = x2 - x1
    dy = y2 - y1

    lower = 0.0
    upper = 1.0

    for p, q in (
        (-dx, x1 - left),
        (dx, right - x1),
        (-dy, y1 - top),
        (dy, bottom - y1),
    ):
        if p == 0:
            if q < 0:
                return False
            continue

        ratio = q / p

        if p < 0:
            lower = max(lower, ratio)
        else:
            upper = min(upper, ratio)

        if lower > upper:
            return False

    return True


def intersects_trajectory(
    rect: Rect,
    trajectory: list[Point] | TrajectoryIndex,
    padding: int = 6,
) -> bool:
    if isinstance(trajectory, TrajectoryIndex):
        return trajectory.intersects(rect, padding)

    if len(trajectory) == 1:
        return segment_intersects_rect(trajectory[0], trajectory[0], rect, padding)

    return any(
        segment_intersects_rect(first, second, rect, padding)
        for first, second in zip(trajectory, trajectory[1:], strict=False)
    )


def place_label_avoiding_trajectory(
    anchor: Point,
    width: int,
    height: int,
    bounds: Rect,
    occupied: list[Rect],
    trajectory: list[Point] | TrajectoryIndex,
    gap: int = 12,
) -> Rect | None:
    fallback = place_label(anchor, width, height, bounds, occupied, gap)

    if fallback is None:
        return None

    if not intersects_trajectory(fallback, trajectory):
        return fallback

    ax, ay = anchor

    positions = [
        (ax + gap, ay + gap),
        (ax - width - gap, ay + gap),
        (ax + gap, ay - height - gap),
        (ax - width - gap, ay - height - gap),
    ]

    for distance in (24, 48, 96, 160, 240):
        positions.extend(
            [
                (ax + distance, ay - height // 2),
                (ax - width - distance, ay - height // 2),
                (ax - width // 2, ay + distance),
                (ax - width // 2, ay - height - distance),
            ]
        )

    candidates: list[Rect] = []
    seen: set[Rect] = set()

    def consider(x: int, y: int) -> None:
        rect = Rect(
            max(bounds.x, min(x, bounds.right - width)),
            max(bounds.y, min(y, bounds.bottom - height)),
            width,
            height,
        )

        if rect in seen:
            return

        seen.add(rect)

        if any(rect.intersects(other, gap) for other in occupied):
            return

        if not intersects_trajectory(rect, trajectory):
            candidates.append(rect)

    for x, y in positions:
        consider(x, y)

    if not candidates:
        for y in range(bounds.y, bounds.bottom - height + 1, height + gap):
            for x in range(bounds.x, bounds.right - width + 1, width + gap):
                consider(x, y)

    return min(
        candidates,
        key=lambda rect: (rect.x + width / 2 - ax) ** 2 + (rect.y + height / 2 - ay) ** 2,
        default=fallback,
    )


class TrajectoryIndex:
    def __init__(
        self,
        trajectory: list[Point],
        cell_size: int = 64,
    ) -> None:
        if cell_size <= 0:
            raise ValueError("Invalid cell size")

        self.cell_size = cell_size
        self._cells: dict[tuple[int, int], list[int]] = {}
        self._segments: list[tuple[Point, Point]] = []
        self._large_segments: list[int] = []

        if len(trajectory) == 1:
            self._add_segment(trajectory[0], trajectory[0])
        else:
            for first, second in zip(trajectory, trajectory[1:], strict=False):
                self._add_segment(first, second)

    def _add_segment(
        self,
        first: Point,
        second: Point,
    ) -> None:
        index = len(self._segments)
        self._segments.append((first, second))

        size = self.cell_size

        left = min(first[0], second[0]) // size
        right = max(first[0], second[0]) // size
        top = min(first[1], second[1]) // size
        bottom = max(first[1], second[1]) // size

        cell_count = (right - left + 1) * (bottom - top + 1)

        if cell_count > 256:
            self._large_segments.append(index)
            return

        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                self._cells.setdefault((x, y), []).append(index)

    def intersects(
        self,
        rect: Rect,
        padding: int = 6,
    ) -> bool:
        size = self.cell_size

        left = (rect.x - padding) // size
        right = (rect.right + padding) // size
        top = (rect.y - padding) // size
        bottom = (rect.bottom + padding) // size

        if padding < 0 or ((right - left + 1) * (bottom - top + 1) > len(self._cells) * 4 + 256):
            return any(
                segment_intersects_rect(first, second, rect, padding)
                for first, second in self._segments
            )

        checked: set[int] = set()

        for index in self._large_segments:
            first, second = self._segments[index]

            if segment_intersects_rect(first, second, rect, padding):
                return True

        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                for index in self._cells.get((x, y), []):
                    if index in checked:
                        continue

                    checked.add(index)
                    first, second = self._segments[index]

                    if segment_intersects_rect(first, second, rect, padding):
                        return True

        return False
