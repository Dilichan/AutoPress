from collections.abc import Sequence
from math import ceil

from src.core.events import InputEvent


def timing_statistics(
    samples: Sequence[float],
) -> dict[str, float]:
    if not samples:
        return {}

    ordered = sorted(abs(value) for value in samples)

    def percentile(value: float) -> float:
        index = max(0, ceil(len(ordered) * value) - 1)
        return round(ordered[index], 6)

    return {
        "mean_ms": round(sum(ordered) / len(ordered), 6),
        "p50_ms": percentile(0.50),
        "p95_ms": percentile(0.95),
        "p99_ms": percentile(0.99),
        "max_ms": round(ordered[-1], 6),
    }


def analyze_timing(
    events: Sequence[InputEvent],
    timestamps_ns: Sequence[int],
    *,
    cycle_started_ns: int | None = None,
) -> dict[str, object]:
    if len(events) != len(timestamps_ns):
        raise ValueError("Event and timestamp counts differ")

    if any(
        timestamps_ns[i] < timestamps_ns[i - 1]
        for i in range(1, len(timestamps_ns))
    ):
        raise ValueError("Timestamps are not monotonic")

    timing: dict[str, object] = {}
    if cycle_started_ns is not None:
        timing["absolute_timeline_error"] = timing_statistics([
            (actual - cycle_started_ns - round(event.time * 1e9)) / 1e6
            for event, actual in zip(events, timestamps_ns, strict=True)
        ])

    if len(events) < 2:
        return {
            **timing,
            "events": len(events),
            "interval_error": {},
            "relative_timeline_error": {},
            "drift_ms": None,
            "events_per_second": None,
        }

    interval_errors = []
    timeline_errors = []

    first_timestamp = timestamps_ns[0]
    first_event_time = events[0].time

    for i in range(1, len(events)):
        expected_interval = (
            events[i].time - events[i - 1].time
        ) * 1000

        actual_interval = (
            timestamps_ns[i] - timestamps_ns[i - 1]
        ) / 1_000_000

        interval_errors.append(
            actual_interval - expected_interval
        )

        expected_elapsed = (
            events[i].time - first_event_time
        ) * 1000

        actual_elapsed = (
            timestamps_ns[i] - first_timestamp
        ) / 1_000_000

        timeline_errors.append(
            actual_elapsed - expected_elapsed
        )

    elapsed = (
        timestamps_ns[-1] - first_timestamp
    ) / 1_000_000_000

    return {
        **timing,
        "events": len(events),
        "interval_error": timing_statistics(interval_errors),
        "relative_timeline_error": timing_statistics(
            timeline_errors
        ),
        "drift_ms": round(timeline_errors[-1], 6),
        "events_per_second": (
            round((len(events) - 1) / elapsed, 2)
            if elapsed > 0 else None
        ),
    }
