from collections import defaultdict
from dataclasses import asdict
from functools import partial
from hashlib import sha256
from heapq import nlargest
from random import Random
from time import perf_counter, process_time
from typing import cast

from scripts.benchmark_combined import CombinedPlayback
from scripts.benchmark_correlation import correlate_delays
from scripts.benchmark_input import MeasuredInputBackend
from scripts.benchmark_resources import memory_mb, sample_resources
from scripts.benchmark_scenario import (
    FINGERPRINT_VERSION,
    HEIGHT,
    SEED,
    WIDTH,
    create_scenario,
    require,
)
from scripts.benchmark_timing import analyze_timing, timing_statistics
from scripts.benchmark_workload import create_macro, validate_variation
from src.core.playback_diagnostics import compare_macros
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.player import MacroPlayer
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import generate_variation_seed


def benchmark_playback(
    points: int,
    actions: int,
    rebuilds: int,
    pattern: str,
    entropy_seed: int | None = None,
    combined: CombinedPlayback | None = None,
    high_resolution: bool = True,
    compact: bool = False,
) -> dict[str, object]:
    exact = pattern == "keyboard_exact"
    workload = "keyboard_only" if exact else pattern

    mode = PlaybackMode.EXACT if exact else PlaybackMode.VARIATION
    parameters = PlaybackParameters()
    bounds = ScreenBounds(0, 0, WIDTH, HEIGHT)

    root = (
        generate_variation_seed()
        if entropy_seed is None else entropy_seed
    )

    rng = Random(root)

    original = create_macro(
        create_scenario(points, actions, workload, SEED),
        points,
    )

    original_snapshot = original.model_dump_json()
    fingerprints: set[str] = set()
    cycles: list[dict[str, object]] = []
    cycle_clock: list[tuple[int, int]] = []

    def record_cycle_timing(preparation_started: int, timeline_started: int) -> None:
        cycle_clock.append((preparation_started, timeline_started))

    before = memory_mb()
    started = perf_counter()
    cpu_started = process_time()

    for cycle in range(rebuilds):
        seed = None if exact else rng.getrandbits(128)
        backend = MeasuredInputBackend(bounds)
        cycle_clock.clear()

        player = MacroPlayer(
            backend,
            high_resolution=high_resolution,
            on_cycle_timing=record_cycle_timing,
            seed_source=(
                None if seed is None
                else partial(int, seed)
            ),
        )

        tick = perf_counter()

        combined_metrics: dict[str, object] = {}

        if combined is None:
            player.play(
                original,
                mode=mode,
                parameters=parameters,
            )
        else:
            combined_metrics = combined.run(
                player, original, mode, parameters
            )

        execution_elapsed = perf_counter() - tick
        playback_elapsed = (
            execution_elapsed if combined is None
            else float(str(combined_metrics['playback_seconds']))
        )

        actual, progress = player.cycle_snapshot()

        if actual is None:
            raise RuntimeError("Playback scenario missing")

        require(
            backend.events == actual.events,
            "Playback event sequence mismatch",
        )
        require(
            progress.event_index == len(original.events) - 1,
            "Incorrect final progress",
        )
        require(
            not player.is_playing,
            "Player did not stop",
        )
        require(
            not backend.held_keys and not backend.held_buttons,
            "Input state was not released",
        )
        require(
            backend.release_offsets == [len(actual.events)],
            "Incorrect release boundary",
        )
        require(len(cycle_clock) == 1, "Expected one playback timeline")
        (preparation_started, timeline_started), = cycle_clock

        if exact:
            require(actual == original, "Exact mode changed macro")
        else:
            validate_variation(
                original, actual, parameters, bounds
            )

        require(
            original.model_dump_json() == original_snapshot,
            "Original macro modified",
        )

        fingerprint = sha256(
            actual.model_dump_json(
                exclude={"id", "created_at"}
            ).encode("utf-8")
        ).hexdigest()

        if not exact:
            require(
                fingerprint not in fingerprints,
                "Repeated variation scenario",
            )

        fingerprints.add(fingerprint)

        diagnostics = compare_macros(
            original,
            actual,
            bounds=None if exact else bounds,
        )

        operations = cast(
            list[dict[str, object]],
            combined_metrics.get("operation_samples", []),
        )

        correlation = correlate_delays(
            backend.events,
            backend.timestamps_ns,
            operations,
        )
        if compact:
            delays = cast(list[dict[str, object]], correlation["delays"])
            most_delayed = nlargest(100, delays, key=lambda delay: float(str(delay["error_ms"])))
            correlation["delays"] = most_delayed
            correlation["recorded_delays"] = len(most_delayed)
            if combined_metrics:
                operation_times: dict[str, list[float]] = defaultdict(list)
                for operation in operations:
                    started_ns = int(str(operation["started_ns"]))
                    finished_ns = int(str(operation["finished_ns"]))
                    operation_times[str(operation["operation"])].append(
                        (finished_ns - started_ns) / 1e6
                    )
                combined_metrics["operation_summary"] = {
                    name: {"count": len(samples), **timing_statistics(samples)}
                    for name, samples in operation_times.items()
                }
                paints = cast(list[dict[str, float]], combined_metrics["paint_samples"])
                combined_metrics["paint_summary"] = {
                    **timing_statistics([paint["elapsed_ms"] for paint in paints]),
                    "count": len(paints),
                    "regional_count": sum(
                        0 < paint["region_pixels"] < paint["window_pixels"] for paint in paints
                    ),
                }
                del combined_metrics["operation_samples"], combined_metrics["paint_samples"]

        cycles.append({
            "cycle": cycle + 1,
            "scheduler_initial": player.scheduler_initial,
            "scheduler_final": player.scheduler_final,
            "scheduler_fallback": (
                high_resolution and player.scheduler_final != "highres"
            ),
            "seed": str(seed) if seed is not None else None,
            "fingerprint": fingerprint,
            "playback_seconds": round(playback_elapsed, 6),
            "execution_seconds": round(execution_elapsed, 6),
            "preparation_seconds": round((timeline_started - preparation_started) / 1e9, 6),
            "time_to_release_seconds": round(
                (backend.release_timestamps_ns[0] - timeline_started) / 1e9, 6
            ),
            "planned_duration_seconds": actual.duration,
            "timing": analyze_timing(
                backend.events,
                backend.timestamps_ns,
                cycle_started_ns=timeline_started,
            ),
            "visualization": combined_metrics or None,
            "delay_correlation": correlation,
            "released_keys": backend.released_keys,
            "released_buttons": backend.released_buttons,
            "memory": memory_mb(),
            "resources": sample_resources(combined.manager.gpu_worker_pid if combined else None),
            **asdict(diagnostics),
        })

        print(
            f"{pattern}: cycle {cycle + 1}/{rebuilds} | "
            f"events={len(actual.events)} | "
            f"playback={playback_elapsed:.3f}s",
            flush=True,
        )

    elapsed = perf_counter() - started
    cpu_elapsed = process_time() - cpu_started

    return {
        "benchmark_schema": 3,
        "trace_detail": "compact" if compact else "full",
        "benchmark_type": (
            "playback" if combined is None else "combined"
        ),
        "requested_scheduler": (
            "highres" if high_resolution else "event"
        ),
        "fingerprint_version": FINGERPRINT_VERSION,
        "pattern": pattern,
        "mode": mode.value,
        "display": combined.overlay.display_metrics() if combined is not None else None,
        "entropy_seed": str(root),
        "entropy_seed_policy": (
            "random" if entropy_seed is None else "fixed"
        ),
        "points": points,
        "actions": actions,
        "total_events": len(original.events),
        "cycles": rebuilds,
        "unique_scenarios": len(fingerprints),
        "cycle_diagnostics": cycles,
        "nominal_duration_seconds": original.duration * rebuilds,
        "elapsed_seconds": round(elapsed, 6),
        "cpu_seconds": round(cpu_elapsed, 6),
        "cpu_core_percent": round(cpu_elapsed / max(elapsed, 0.001) * 100, 2),
        "memory_before": before,
        "memory_after": memory_mb(),
        "correctness": "PASS",
    }
