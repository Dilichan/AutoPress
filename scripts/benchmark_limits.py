from math import ceil
from typing import Literal

BenchmarkType = Literal["render", "playback", "combined", "resilience"]
BENCHMARK_TYPES = ("render", "playback", "combined", "resilience")

RENDER_TIMEOUTS = {
    "quick": 60,
    "standard": 180,
    "heavy": 600,
    "extreme": 1800,
    "endurance": 1200,
    "release": 600,
}


def calculate_timeout(
    profile: str,
    benchmark_type: BenchmarkType,
    nominal_duration: float,
) -> int:
    render_timeout = RENDER_TIMEOUTS[profile]

    if nominal_duration < 0:
        raise ValueError("Duration must be non-negative")

    if benchmark_type in ("render", "resilience"):
        return render_timeout

    playback_timeout = ceil(
        nominal_duration * 1.15 + 60
    )

    if benchmark_type == "playback":
        return playback_timeout

    if benchmark_type == "combined":
        return playback_timeout + render_timeout

    raise ValueError("Unknown benchmark type")
