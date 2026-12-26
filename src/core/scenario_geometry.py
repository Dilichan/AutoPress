from __future__ import annotations

from collections.abc import Iterator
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



class OccupiedIndex:
    """Spatial hash for occupied label rectangles."""

    def __init__(self, cell_size: int = 128) -> None:
        if cell_size <= 0:
            raise ValueError("Invalid cell size")

        self.cell_size = cell_size
        self._cells: dict[tuple[int, int], list[Rect]] = {}
        self._rectangles: list[Rect] = []

    def append(self, rect: Rect) -> None:
        self._rectangles.append(rect)
        size = self.cell_size

        for y in range(rect.y // size, rect.bottom // size + 1):
            for x in range(rect.x // size, rect.right // size + 1):
                self._cells.setdefault((x, y), []).append(rect)

    def rectangles(self) -> Iterator[Rect]:
        return iter(self._rectangles)

    def intersects(self, rect: Rect, gap: int = 0) -> bool:
        if gap < 0:
            raise ValueError("Invalid gap")

        size = self.cell_size

        left = (rect.x - gap) // size
        right = (rect.right + gap) // size
        top = (rect.y - gap) // size
        bottom = (rect.bottom + gap) // size

        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                for other in self._cells.get((x, y), ()):
                    if x != max(left, other.x // size):
                        continue

                    if y != max(top, other.y // size):
                        continue

                    if rect.intersects(other, gap):
                        return True

        return False


def intersects_occupied(
    rect: Rect,
    occupied: list[Rect] | OccupiedIndex,
    gap: int = 0,
) -> bool:
    if isinstance(occupied, OccupiedIndex):
        return occupied.intersects(rect, gap)

    return any(rect.intersects(other, gap) for other in occupied)


def _free_grid_positions(
    width: int,
    height: int,
    bounds: Rect,
    occupied: list[Rect] | OccupiedIndex,
    gap: int,
) -> Iterator[Point]:
    step_x = width + gap
    step_y = height + gap

    columns = (bounds.width - width) // step_x + 1
    rows = (bounds.height - height) // step_y + 1

    if columns <= 0 or rows <= 0:
        return

    full_mask = (1 << columns) - 1
    masks = [full_mask] * rows
    active_rows = rows

    rectangles = (
        occupied.rectangles()
        if isinstance(occupied, OccupiedIndex)
        else iter(occupied)
    )

    for other in rectangles:
        left = max(
            0,
            (other.x - width - gap - bounds.x) // step_x + 1,
        )
        right = min(
            columns - 1,
            (other.right + gap - bounds.x - 1) // step_x,
        )
        top = max(
            0,
            (other.y - height - gap - bounds.y) // step_y + 1,
        )
        bottom = min(
            rows - 1,
            (other.bottom + gap - bounds.y - 1) // step_y,
        )

        if left > right or top > bottom:
            continue

        blocked = ((1 << (right - left + 1)) - 1) << left

        for row in range(top, bottom + 1):
            previous = masks[row]

            if not previous:
                continue

            masks[row] = previous & ~blocked

            if not masks[row]:
                active_rows -= 1

        if active_rows == 0:
            return

    for row, mask in enumerate(masks):
        y = bounds.y + row * step_y

        while mask:
            bit = mask & -mask
            column = bit.bit_length() - 1
            yield bounds.x + column * step_x, y
            mask ^= bit


def place_label(
    anchor: Point,
    width: int,
    height: int,
    bounds: Rect,
    occupied: list[Rect] | OccupiedIndex,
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
        return bounds.contains(rect) and not intersects_occupied(rect, occupied, gap)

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

    best: Rect | None = None
    best_distance = float("inf")

    half_width = width / 2
    half_height = height / 2

    for x, y in _free_grid_positions(
        width, height, bounds, occupied, gap
    ):
        distance = (
            (x + half_width - ax) ** 2
            + (y + half_height - ay) ** 2
        )

        if distance >= best_distance:
            continue

        best = Rect(x, y, width, height)
        best_distance = distance

    return best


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
    occupied: list[Rect] | OccupiedIndex,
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

    best: Rect | None = None
    best_distance = float("inf")
    seen: set[Rect] = set()

    half_width = width / 2
    half_height = height / 2

    def consider(
        x: int,
        y: int,
        *,
        occupancy_checked: bool = False,
    ) -> None:
        nonlocal best, best_distance

        rect = Rect(
            max(bounds.x, min(x, bounds.right - width)),
            max(bounds.y, min(y, bounds.bottom - height)),
            width,
            height,
        )

        if rect in seen:
            return

        seen.add(rect)

        distance = (
            (rect.x + half_width - ax) ** 2
            + (rect.y + half_height - ay) ** 2
        )

        if distance >= best_distance:
            return

        if not occupancy_checked and intersects_occupied(
            rect, occupied, gap
        ):
            return

        if not intersects_trajectory(rect, trajectory):
            best = rect
            best_distance = distance

    for x, y in positions:
        consider(x, y)

    if best is None:
        for x, y in _free_grid_positions(
            width, height, bounds, occupied, gap
        ):
            consider(x, y, occupancy_checked=True)

    return best if best is not None else fallback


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
        self._intersection_cache: dict[tuple[Rect, int], bool] = {}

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

        if cell_count > 4096:
            self._large_segments.append(index)
            return

        if first[1] > second[1]:
            first, second = second, first

        x1, y1 = first
        x2, y2 = second
        dx = x2 - x1
        dy = y2 - y1

        for y in range(top, bottom + 1):
            if dy == 0:
                row_left = left
                row_right = right
            else:
                low = max(0, y * size - y1)
                high = min(dy, (y + 1) * size - y1)

                start = x1 * dy + dx * low
                end = x1 * dy + dx * high

                divisor = dy * size

                row_left = max(
                    left, min(start, end) // divisor
                )
                row_right = min(
                    right, max(start, end) // divisor
                )

            for x in range(row_left, row_right + 1):
                self._cells.setdefault((x, y), []).append(index)

    def intersects(
        self,
        rect: Rect,
        padding: int = 6,
    ) -> bool:
        key = (rect, padding)

        if key in self._intersection_cache:
            return self._intersection_cache[key]

        result = self._intersects_uncached(rect, padding)

        if len(self._intersection_cache) >= 32768:
            self._intersection_cache.clear()

        self._intersection_cache[key] = result
        return result

    def _intersects_uncached(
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
