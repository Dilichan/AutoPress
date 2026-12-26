from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PlaybackParameters:
    position_px: int = 5
    time_percent: float = 0.3

    def __post_init__(self) -> None:
        if not 0 <= self.position_px <= 100:
            raise ValueError("Invalid position tolerance")

        if not 0 <= self.time_percent <= 100:
            raise ValueError("Invalid time tolerance")

    @property
    def time_ratio(self) -> float:
        return self.time_percent / 100
