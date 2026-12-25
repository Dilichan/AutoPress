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


def test_spans_stay_ordered_across_multiple_delays() -> None:
    result = correlate_delays(
        events(0, 0.001, 0.002, 0.003, 0.004),
        [0, 10_000_000, 11_000_000, 20_000_000, 30_000_000],
        [
            operation("late", 21_000_000, 22_000_000),
            operation("early", 0, 8_000_000),
            operation("nested", 2_000_000, 29_000_000),
            operation("skipped_interval", 10_000_000, 11_000_000),
            operation("outer", 0, 30_000_000),
            operation("empty", 12_000_000, 12_000_000),
        ],
    )

    assert result["operation_counts"] == {"early": 1, "outer": 3, "nested": 3, "late": 1}
    delays = result["delays"]
    assert isinstance(delays, list)
    assert [item["event_index"] for item in delays] == [1, 3, 4]
    assert [[span["operation"] for span in item["overlaps"]] for item in delays] == [
        ["early", "outer", "nested"],
        ["outer", "nested"],
        ["outer", "nested", "late"],
    ]


def test_timestamps_must_be_monotonic() -> None:
    with pytest.raises(ValueError, match="not monotonic"):
        correlate_delays(events(0, 0.001, 0.002), [0, 10_000_000, 5_000_000], [])
