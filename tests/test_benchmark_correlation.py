from unittest.mock import Mock

import pytest

from scripts.benchmark_correlation import correlate_delays


def events(*times: float) -> list[Mock]:
    return [Mock(time=value) for value in times]


def operation(
    name: str, start: int, end: int
) -> dict[str, object]:
    return {
        "operation": name,
        "started_ns": start,
        "finished_ns": end,
    }


def test_normal_intervals() -> None:
    result = correlate_delays(
        events(0, 0.001, 0.002),
        [0, 1_000_000, 2_000_000],
        [],
    )
    assert result["delay_count"] == 0


def test_delay_without_gui() -> None:
    result = correlate_delays(
        events(0, 0.001),
        [0, 10_000_000],
        [],
    )
    assert result["delay_count"] == 1
    assert result["unmatched_count"] == 1
    assert result["matched_count"] == 0


def test_nested_operations() -> None:
    result = correlate_delays(
        events(0, 0.001),
        [0, 10_000_000],
        [
            operation("paint_event", 0, 12_000_000),
            operation("ensure_cache", 1_000_000, 9_000_000),
            operation("draw_groups", 2_000_000, 8_000_000),
        ],
    )
    assert result["matched_count"] == 1
    assert result["operation_counts"] == {
        "paint_event": 1,
        "ensure_cache": 1,
        "draw_groups": 1,
    }


def test_touching_boundaries() -> None:
    result = correlate_delays(
        events(0, 0.001),
        [5_000_000, 15_000_000],
        [
            operation("before", 0, 5_000_000),
            operation("after", 15_000_000, 20_000_000),
        ],
    )
    assert result["unmatched_count"] == 1


def test_threshold_boundary() -> None:
    result = correlate_delays(
        events(0, 0.001),
        [0, 4_000_000],
        [],
    )
    assert result["delay_count"] == 0


def test_duplicate_operation_names() -> None:
    result = correlate_delays(
        events(0, 0.001),
        [0, 10_000_000],
        [
            operation("paint_event", 0, 4_000_000),
            operation("paint_event", 5_000_000, 9_000_000),
        ],
    )
    assert result["operation_counts"] == {"paint_event": 1}


def test_negative_interval_error() -> None:
    result = correlate_delays(
        events(0, 0.010),
        [0, 1_000_000],
        [],
    )
    assert result["delay_count"] == 0


def test_empty_input() -> None:
    result = correlate_delays([], [], [])
    assert result["delay_count"] == 0


def test_timestamp_count_mismatch() -> None:
    with pytest.raises(ValueError):
        correlate_delays(events(0, 0.001), [0], [])
