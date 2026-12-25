import argparse
import json
from collections.abc import Callable
from dataclasses import asdict
from hashlib import sha256
from math import ceil, cos, pi, sin
from pathlib import Path
from random import Random
from time import perf_counter, process_time

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication

from scripts.benchmark_limits import BENCHMARK_TYPES
from scripts.benchmark_overlay import (
    MeasuredScenarioOverlay,
    wait_for_rendered_frame,
)
from scripts.benchmark_rendering import MeasuredRenderManager
from scripts.benchmark_resources import memory_mb, sample_resources
from scripts.benchmark_workload import create_macro, validate_variation
from src.core.monitor_geometry import MonitorGeometry
from src.core.playback_diagnostics import compare_macros
from src.core.playback_parameters import PlaybackParameters
from src.core.scenario import Scenario, ScenarioAction, build_scenario
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import (
    build_variation_scenario,
    generate_variation_seed,
)
from src.rendering.manager import RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.version import APP_VERSION

PROFILES = {
    "quick": (1_000, 50, 50, 2),
    "standard": (10_000, 500, 500, 5),
    "heavy": (100_000, 5_000, 2_000, 10),
    "extreme": (1_000_000, 50_000, 10_000, 3),
    "endurance": (10_000, 500, 500, 60),
    "release": (100_000, 5_000, 2_000, 3),
}

PATTERNS = (
    "linear",
    "dense",
    "random_walk",
    "scatter",
    "stationary",
    "zigzag",
    "spiral",
    "edge_tracking",
    "corner_jumps",
    "clustered",
    "keyboard_only",
    "keyboard_exact",
    "mixed_input",
)

WIDTH = 2560
HEIGHT = 1440
SEED = 42
FINGERPRINT_VERSION = 1


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def statistics(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)

    def percentile(value: float) -> float:
        index = max(0, ceil(len(ordered) * value) - 1)
        return round(ordered[index], 3)

    return {
        "mean_ms": round(sum(samples) / len(samples), 3),
        "p50_ms": percentile(0.50),
        "p95_ms": percentile(0.95),
        "p99_ms": percentile(0.99),
        "max_ms": round(max(samples), 3),
    }


def measure(operation: Callable[[], None]) -> float:
    started = perf_counter()
    operation()
    return (perf_counter() - started) * 1000


def create_scenario(
    points: int,
    actions: int,
    pattern: str,
    seed: int,
) -> Scenario:
    rng = Random(seed)
    trajectory: list[tuple[int, int]] = []

    x, y = WIDTH // 2, HEIGHT // 2

    for i in range(points):
        if pattern == "linear":
            x = 100 + i % (WIDTH - 200)
            y = 100 + (i * 3) % (HEIGHT - 200)
        elif pattern == "dense":
            x = WIDTH // 2 + rng.randint(-100, 100)
            y = HEIGHT // 2 + rng.randint(-100, 100)
        elif pattern == "random_walk":
            x = max(0, min(WIDTH - 1, x + rng.randint(-30, 30)))
            y = max(0, min(HEIGHT - 1, y + rng.randint(-30, 30)))
        elif pattern == "stationary":
            x, y = WIDTH // 2, HEIGHT // 2
        elif pattern == "zigzag":
            x = 20 if i % 2 == 0 else WIDTH - 21
            y = 20 + i % (HEIGHT - 40)
        elif pattern == "spiral":
            angle = i * 0.035
            radius = i / max(1, points - 1)
            x = round(WIDTH / 2 + (WIDTH / 2 - 20) * radius * cos(angle))
            y = round(HEIGHT / 2 + (HEIGHT / 2 - 20) * radius * sin(angle))
        elif pattern == "edge_tracking":
            perimeter = 2 * (WIDTH + HEIGHT - 2)
            offset = i % perimeter
            if offset < WIDTH:
                x, y = offset, 0
            elif offset < WIDTH + HEIGHT - 1:
                x, y = WIDTH - 1, offset - WIDTH + 1
            elif offset < 2 * WIDTH + HEIGHT - 2:
                x, y = 2 * WIDTH + HEIGHT - 3 - offset, HEIGHT - 1
            else:
                x, y = 0, perimeter - offset
        elif pattern == "corner_jumps":
            corners = (
                (10, 10),
                (WIDTH - 11, HEIGHT - 11),
                (WIDTH - 11, 10),
                (10, HEIGHT - 11),
            )
            x, y = corners[i % len(corners)]
        elif pattern == "clustered":
            centers = (
                (WIDTH // 4, HEIGHT // 4),
                (WIDTH * 3 // 4, HEIGHT // 4),
                (WIDTH // 4, HEIGHT * 3 // 4),
                (WIDTH * 3 // 4, HEIGHT * 3 // 4),
            )
            cx, cy = centers[(i // 100) % len(centers)]
            x = cx + rng.randint(-80, 80)
            y = cy + rng.randint(-80, 80)
        elif pattern == "keyboard_only":
            x, y = WIDTH // 2, HEIGHT // 2
        elif pattern == "mixed_input":
            x = round(WIDTH / 2 + (WIDTH / 3) * sin(i * pi / 180))
            y = round(HEIGHT / 2 + (HEIGHT / 3) * cos(i * pi / 90))
        elif pattern == "scatter":
            x = rng.randrange(WIDTH)
            y = rng.randrange(HEIGHT)
        else:
            raise ValueError(f"Unknown pattern: {pattern}")

        trajectory.append((x, y))

    scenario_actions = []

    for i in range(actions):
        index = i * points // actions

        position: tuple[int, int] | None = trajectory[index]
        label = "A" if pattern == "dense" else "ABCDE"[i % 5]

        if pattern == "stationary":
            label = "LMB"
        elif pattern == "keyboard_only":
            position = None
            label = ("Ctrl+C", "Ctrl+V", "Enter", "Tab")[i // 100 % 4]
        elif pattern == "mixed_input":
            label = ("LMB", "RMB", "Ctrl+A", "WheelUp", "Enter")[i % 5]
            if i % 5 in (2, 4):
                position = None

        scenario_actions.append(
            ScenarioAction(
                number=i + 1,
                event_index=index,
                time=index * 0.001,
                label=label,
                position=position,
            )
        )

    return Scenario(
        duration=points * 0.001,
        trajectory=[] if pattern == "keyboard_only" else trajectory,
        actions=scenario_actions,
    )


class ProfiledOverlay(MeasuredScenarioOverlay):
    def __init__(self) -> None:
        super().__init__()
        self.timings: dict[str, list[float]] = {
            "trajectory": [],
            "groups": [],
            "progress_paint": [],
        }

    def _draw_trajectory(self, painter: QPainter) -> None:
        started = perf_counter()
        try:
            super()._draw_trajectory(painter)
        finally:
            self.timings["trajectory"].append(
                (perf_counter() - started) * 1000
            )

    def _draw_groups(
        self, painter: QPainter, points: tuple[tuple[float, float], ...] | None = None
    ) -> None:
        started = perf_counter()
        try:
            super()._draw_groups(painter, points)
        finally:
            self.timings["groups"].append(
                (perf_counter() - started) * 1000
            )

    def _draw_progress(self, painter: QPainter) -> None:
        started = perf_counter()
        try:
            super()._draw_progress(painter)
        finally:
            self.timings["progress_paint"].append(
                (perf_counter() - started) * 1000
            )


def benchmark(
    app: QApplication,
    points: int,
    actions: int,
    updates: int,
    rebuilds: int,
    pattern: str,
    render_mode: RenderMode = RenderMode.AUTO,
    entropy_seed: int | None = None,
    compact: bool = False,
) -> dict[str, object]:
    overlay = ProfiledOverlay()
    manager = MeasuredRenderManager(mode=render_mode)
    dispatcher = MultiRenderDispatcher(manager)
    overlay.attach_dispatcher(dispatcher)
    overlay.resize(WIDTH, HEIGHT)
    overlay.set_monitor(
        MonitorGeometry(
            name="Benchmark",
            x=0,
            y=0,
            width=WIDTH,
            height=HEIGHT,
            primary=True,
        )
    )

    grouping: list[float] = []
    rendering: list[float] = []
    progress: list[float] = []

    memory_history: list[dict[str, object]] = []
    before = memory_mb()
    started = perf_counter()
    cpu_started = process_time()

    exact = pattern == "keyboard_exact"
    workload = "keyboard_only" if exact else pattern

    parameters = PlaybackParameters()
    bounds = ScreenBounds(0, 0, WIDTH, HEIGHT)

    generation: list[float] = []
    diagnostics_times: list[float] = []
    validation_times: list[float] = []
    scenario_build_times: list[float] = []
    cycle_diagnostics: list[dict[str, object]] = []
    fingerprints: set[str] = set()
    paint_samples: list[dict[str, object]] = []
    delivery_samples: list[dict[str, object]] = []
    entropy_root = (
        generate_variation_seed()
        if entropy_seed is None else entropy_seed
    )
    entropy_rng = Random(entropy_root)

    try:
        original = create_macro(
            create_scenario(points, actions, workload, SEED),
            points,
        )
        original_snapshot = original.model_dump_json()
        total_events = len(original.events)

        for cycle in range(rebuilds):
            seed = None if exact else entropy_rng.getrandbits(128)

            tick = perf_counter()

            actual = (
                original
                if seed is None
                else build_variation_scenario(
                    original, parameters, bounds, seed
                )
            )

            generation.append((perf_counter() - tick) * 1000)

            tick = perf_counter()
            diagnostics = compare_macros(
                original, actual, bounds=None if exact else bounds
            )
            diagnostics_times.append((perf_counter() - tick) * 1000)

            tick = perf_counter()

            if exact:
                require(actual == original, "Exact mode changed macro")
            else:
                validate_variation(original, actual, parameters, bounds)
                require(
                    diagnostics.changed_events > 0,
                    "Variation produced no changes",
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

            validation_times.append((perf_counter() - tick) * 1000)

            tick = perf_counter()
            scenario = build_scenario(actual)
            scenario_build_times.append((perf_counter() - tick) * 1000)

            cycle_diagnostics.append({
                "cycle": cycle + 1,
                "seed": str(seed) if seed is not None else None,
                "fingerprint": fingerprint,
                **asdict(diagnostics),
            })

            print(
                f"  mode={'EXACT' if exact else 'VARIATION'} | "
                f"events={total_events} | "
                f"generation={generation[-1]:.2f} ms | "
                f"changed={diagnostics.changed_events}",
                flush=True,
            )

            overlay.reset_measurements()
            frame_started = perf_counter()
            grouping_started = perf_counter()
            overlay.set_scenario(scenario)
            grouping.append((perf_counter() - grouping_started) * 1000)

            overlay.show()
            wait_for_rendered_frame(app, overlay)
            rendering.append((perf_counter() - frame_started) * 1000)
            trajectory_background = overlay._trajectory_background
            require(trajectory_background is not None, "Trajectory cache missing")

            background = overlay._background

            require(
                background is not None,
                "Background cache missing",
            )
            require(
                sum(len(group.actions) for group in overlay._groups)
                == actions,
                "Actions lost during grouping",
            )

            overlay.show()
            app.processEvents()

            for i in range(updates):
                index = i * (total_events - 1) // max(1, updates - 1)

                def update(index: int = index) -> None:
                    overlay.set_progress(index)
                    app.processEvents()

                progress.append(measure(update))

                require(
                    overlay._background is background,
                    "Progress invalidated background cache",
                )
                require(
                    overlay._trajectory_background is trajectory_background,
                    "Progress invalidated trajectory cache",
                )

            require(
                overlay._completed_index == total_events - 1,
                "Incorrect final progress",
            )

            overlay.reset_progress()
            app.processEvents()

            require(
                overlay._completed_index == -1,
                "Progress reset failed",
            )

            if not compact:
                paint_samples.extend(
                    {"cycle": cycle + 1, **asdict(sample)}
                    for sample in overlay.paint_samples
                )
            delivery_samples.extend(
                {"cycle": cycle + 1, **asdict(sample)}
                for sample in overlay.delivery_samples
            )

            memory_history.append({
                "cycle": float(cycle + 1),
                "elapsed_seconds": round(perf_counter() - started, 3),
                **memory_mb(),
                "resources": sample_resources(manager.gpu_worker_pid),
            })

            print(
                f"  trajectory={manager.samples()[-1].elapsed_ms:.2f} ms | "
                f"groups={overlay.timings['groups'][-1]:.2f} ms",
                flush=True,
            )

            print(
                f"{pattern}: rebuild {cycle + 1}/{rebuilds}, "
                f"render={rendering[-1]:.2f} ms",
                flush=True,
            )

        elapsed = perf_counter() - started
        cpu_elapsed = process_time() - cpu_started

        return {
            "pattern": pattern,
            "benchmark_schema": 3,
            "trace_detail": "compact" if compact else "full",
            "requested_backend": render_mode.value,
            "entropy_seed": str(entropy_root),
            "entropy_seed_policy": "random" if entropy_seed is None else "fixed",
            "render_samples": [asdict(s) for s in manager.samples()],
            "fingerprint_version": FINGERPRINT_VERSION,
            "paint_samples": paint_samples,
            "delivery_samples": delivery_samples,
            "mode": "exact" if exact else "variation",
            "display": overlay.display_metrics(),
            "total_events": total_events,
            "trajectory_points": len(scenario.trajectory),
            "position_tolerance_px": 0 if exact else parameters.position_px,
            "time_tolerance_percent": 0 if exact else parameters.time_percent,
            "variation_generation": statistics(generation),
            "diagnostics": statistics(diagnostics_times),
            "validation": statistics(validation_times),
            "scenario_build": statistics(scenario_build_times),
            "unique_scenarios": len(fingerprints),
            "cycle_diagnostics": cycle_diagnostics,
            "points": points,
            "actions": actions,
            "groups": len(overlay._groups),
            "visible_rows": len(overlay._rows),
            "progress_samples": len(progress),
            "grouping": statistics(grouping),
            "rendering": statistics(rendering),
            "progress": statistics(progress),
            "components": {
                name: {
                    "calls": len(samples),
                    "total_ms": round(sum(samples), 3),
                    **statistics(samples),
                }
                for name, samples in overlay.timings.items()
                if samples
            },
            "memory_history": memory_history,
            "cpu_core_percent": round(
                cpu_elapsed / max(elapsed, 0.001) * 100,
                2,
            ),
            "memory_before": before,
            "memory_after": memory_mb(),
            "elapsed_seconds": round(elapsed, 3),
            "cpu_seconds": round(cpu_elapsed, 6),
            "correctness": "PASS",
        }

    finally:
        overlay.detach_dispatcher()
        overlay.close()
        require(dispatcher.close(10), "Dispatcher shutdown failed")
        overlay.deleteLater()
        app.processEvents()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile",
        choices=PROFILES,
        default="standard",
    )
    parser.add_argument(
        "--pattern",
        choices=("all", *PATTERNS),
        default="all",
    )
    parser.add_argument(
        "--renderer",
        choices=[mode.value for mode in RenderMode],
        default="auto",
    )
    parser.add_argument(
        "--entropy-seed",
        type=int,
        default=None,
    )
    parser.add_argument(
        "--benchmark",
        choices=BENCHMARK_TYPES,
        default="render",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument(
        "--scheduler",
        choices=("event", "highres"),
        default="highres",
    )
    args = parser.parse_args()

    points, actions, updates, rebuilds = PROFILES[args.profile]

    if args.benchmark == "resilience":
        if args.pattern not in ("all", "mixed_input"):
            parser.error("The resilience benchmark uses the mixed_input pattern")
        patterns = ["mixed_input"]
    else:
        patterns = list(PATTERNS) if args.pattern == "all" else [args.pattern]

    from scripts.benchmark_combined import CombinedPlayback
    from scripts.benchmark_playback import benchmark_playback
    from scripts.benchmark_resilience import benchmark_resilience

    app = QApplication([]) if args.benchmark in ("render", "combined") else None
    results = []

    for pattern in patterns:
        if args.benchmark == "render":
            assert app is not None
            result = benchmark(
                app, points, actions, updates, rebuilds, pattern,
                RenderMode(args.renderer),
                args.entropy_seed,
                compact=args.compact,
            )
        elif args.benchmark == "resilience":
            result = benchmark_resilience(points, actions, rebuilds, args.entropy_seed)
        else:
            combined = (
                CombinedPlayback(
                    app, WIDTH, HEIGHT, RenderMode(args.renderer)
                )
                if app is not None else None
            )
            try:
                result = benchmark_playback(
                    points, actions, rebuilds, pattern,
                    args.entropy_seed, combined,
                    high_resolution=args.scheduler == "highres",
                    compact=args.compact,
                )
            finally:
                if combined is not None:
                    combined.close()

        result["requested_scheduler"] = (
            args.scheduler if args.benchmark in ("playback", "combined") else None
        )
        result["benchmark_type"] = args.benchmark
        result["requested_backend"] = (
            args.renderer if args.benchmark in ("render", "combined") else None
        )
        results.append(result)
        print(json.dumps(result, indent=2), flush=True)

    report = {
        "version": APP_VERSION,
        "profile": args.profile,
        "resolution": [WIDTH, HEIGHT],
        "seed": SEED,
        "results": results,
    }

    directory = Path("build") / "benchmarks"
    directory.mkdir(parents=True, exist_ok=True)

    path = args.output or directory / (
        f"scenario-{APP_VERSION}-{args.profile}-{args.pattern}-"
        f"{args.renderer}-{args.benchmark}-{args.scheduler}.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)

    print(f"Report: {path}")
    print("Correctness checks: PASS")


if __name__ == "__main__":
    main()
