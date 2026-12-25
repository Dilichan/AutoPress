from dataclasses import dataclass

from src.core.scenario import Point


@dataclass(frozen=True, slots=True)
class MonitorGeometry:
    name: str
    x: int
    y: int
    width: int
    height: int
    scale: float = 1.0
    primary: bool = False

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Invalid monitor dimensions")

        if self.scale <= 0:
            raise ValueError("Invalid monitor scale")

    def contains(self, point: Point) -> bool:
        x, y = point

        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height

    def to_local(self, point: Point) -> tuple[float, float]:
        return (
            (point[0] - self.x) / self.scale,
            (point[1] - self.y) / self.scale,
        )

    @property
    def logical_width(self) -> int:
        return round(self.width / self.scale)

    @property
    def logical_height(self) -> int:
        return round(self.height / self.scale)


def find_monitor(
    point: Point | None,
    monitors: list[MonitorGeometry],
) -> MonitorGeometry | None:
    if point is None:
        return next(
            (monitor for monitor in monitors if monitor.primary),
            monitors[0] if monitors else None,
        )

    return next(
        (monitor for monitor in monitors if monitor.contains(point)),
        None,
    )
