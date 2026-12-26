from collections.abc import Iterable

from src.core.screen_bounds import ScreenBounds


class CoordinateNormalizer:
    def __init__(self, monitors: Iterable[ScreenBounds]) -> None:
        self._monitors = tuple(monitors)

        if not self._monitors:
            raise ValueError("At least one monitor is required")

    def normalize(self, x: int, y: int) -> tuple[int, int]:
        if len(self._monitors) == 1:
            return self._monitors[0].clamp(x, y)

        for monitor in self._monitors:
            if monitor.contains(x, y):
                return x, y

        best = self._monitors[0].clamp(x, y)
        best_distance = (x - best[0]) ** 2 + (y - best[1]) ** 2

        for monitor in self._monitors[1:]:
            candidate = monitor.clamp(x, y)
            distance = (x - candidate[0]) ** 2 + (y - candidate[1]) ** 2

            if distance < best_distance:
                best = candidate
                best_distance = distance

        return best
