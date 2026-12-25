from enum import StrEnum


class PlaybackMode(StrEnum):
    EXACT = "exact"
    VARIATION = "variation"

    @property
    def label(self) -> str:
        if self is PlaybackMode.EXACT:
            return "Точное воспроизведение"

        return "Воспроизведение с вариативностью"
