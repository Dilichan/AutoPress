import pytest

from scripts.benchmark_timing import analyze_timing
from src.core.events import MouseMoveEvent


def test_perfect_timing() -> None:
    events = [
        MouseMoveEvent(time=i * 0.01, x=i, y=i)
        for i in range(3)
    ]

    result = analyze_timing(
        events, [0, 10_000_000, 20_000_000]
    )

    assert result["drift_ms"] == 0
    assert result["events_per_second"] == 100
    assert result["interval_error"] == {
        "mean_ms": 0,
        "p50_ms": 0,
        "p95_ms": 0,
        "p99_ms": 0,
        "max_ms": 0,
    }


def test_timing_drift() -> None:
    events = [
        MouseMoveEvent(time=i * 0.01, x=i, y=i)
        for i in range(3)
    ]

    result = analyze_timing(
        events, [0, 11_000_000, 22_000_000]
    )

    assert result["drift_ms"] == 2
    assert result["interval_error"] == {
        "mean_ms": 1,
        "p50_ms": 1,
        "p95_ms": 1,
        "p99_ms": 1,
        "max_ms": 1,
    }


def test_empty_timing() -> None:
    result = analyze_timing([], [])

    assert result["events"] == 0
    assert result["drift_ms"] is None


def test_invalid_timestamp_count() -> None:
    with pytest.raises(ValueError):
        analyze_timing([], [0])


def test_non_monotonic_timestamps() -> None:
    events = [
        MouseMoveEvent(time=i * 0.01, x=i, y=i)
        for i in range(2)
    ]

    with pytest.raises(ValueError):
        analyze_timing(events, [100, 50])
