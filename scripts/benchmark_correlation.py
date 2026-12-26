from collections.abc import Sequence

from src.core.events import InputEvent


def correlate_delays(
    events: Sequence[InputEvent],
    timestamps_ns: Sequence[int],
    operations: Sequence[dict[str, object]],
    threshold_ms: float = 3.0,
) -> dict[str, object]:
    if len(events) != len(timestamps_ns):
        raise ValueError("Event and timestamp counts differ")

    spans = sorted(
        (
            int(str(operation["started_ns"])),
            int(str(operation["finished_ns"])),
            str(operation["operation"]),
        )
        for operation in operations
    )

    delays: list[dict[str, object]] = []
    counts: dict[str, int] = {}
    matched = 0
    active: list[tuple[int, int, str]] = []
    next_span = 0

    for i in range(1, len(events)):
        start = timestamps_ns[i - 1]
        end = timestamps_ns[i]
        if end < start:
            raise ValueError("Timestamps are not monotonic")

        expected = (events[i].time - events[i - 1].time) * 1000
        actual = (end - start) / 1e6
        error = actual - expected

        if error <= threshold_ms:
            continue

        overlaps: list[dict[str, object]] = []
        names: set[str] = set()

        # Each interval starts after the previous one, so expired spans stay retired.
        active = [span for span in active if span[1] > start]
        while next_span < len(spans) and spans[next_span][0] < end:
            span = spans[next_span]
            next_span += 1
            if span[1] > start and span[1] > span[0]:
                active.append(span)

        for op_start, op_end, name in active:
            overlap = min(end, op_end) - max(start, op_start)

            if overlap <= 0:
                continue

            overlaps.append({
                "operation": name,
                "duration_ms": round((op_end - op_start) / 1e6, 6),
                "overlap_ms": round(overlap / 1e6, 6),
            })
            names.add(name)

        if overlaps:
            matched += 1

        for name in names:
            counts[name] = counts.get(name, 0) + 1

        delays.append({
            "event_index": i,
            "started_ns": start,
            "finished_ns": end,
            "expected_ms": round(expected, 6),
            "actual_ms": round(actual, 6),
            "error_ms": round(error, 6),
            "overlaps": overlaps,
        })

    return {
        "threshold_ms": threshold_ms,
        "delay_count": len(delays),
        "matched_count": matched,
        "unmatched_count": len(delays) - matched,
        "operation_counts": counts,
        "delays": delays,
    }
