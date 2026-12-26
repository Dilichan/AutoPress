import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from scripts.benchmark_limits import BENCHMARK_TYPES, RENDER_TIMEOUTS, calculate_timeout
from scripts.benchmark_metadata import collect_metadata
from scripts.benchmark_scenario import HEIGHT, PATTERNS, PROFILES, SEED, WIDTH
from src.core.variation_scenario import generate_variation_seed
from src.rendering.manager import RenderMode
from src.version import APP_VERSION

TIMEOUTS = RENDER_TIMEOUTS


def save_report(path: Path, report: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile",
        choices=TIMEOUTS,
        default="standard",
    )
    parser.add_argument(
        "--pattern",
        choices=("all", *PATTERNS),
        default="all",
    )
    parser.add_argument(
        "--benchmark",
        choices=BENCHMARK_TYPES,
        default="render",
    )
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--compact", action="store_true")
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
        "--scheduler",
        choices=("event", "highres"),
        default="highres",
    )
    args = parser.parse_args()

    patterns: tuple[str, ...]
    if args.benchmark == "resilience":
        if args.pattern not in ("all", "mixed_input"):
            parser.error("The resilience benchmark uses the mixed_input pattern")
        patterns = ("mixed_input",)
    else:
        patterns = PATTERNS if args.pattern == "all" else (args.pattern,)

    entropy_seed = (
        generate_variation_seed()
        if args.entropy_seed is None else args.entropy_seed
    )

    points, actions, updates, cycles = PROFILES[args.profile]
    nominal_duration = points * 0.001 * cycles if args.benchmark != "resilience" else 0.0
    timeout = (
        args.timeout if args.timeout is not None
        else calculate_timeout(
            args.profile, args.benchmark, nominal_duration
        )
    )
    requested_backend = args.renderer if args.benchmark in ("render", "combined") else None
    requested_scheduler = args.scheduler if args.benchmark in ("playback", "combined") else None

    if timeout <= 0:
        parser.error("Timeout must be positive")

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")

    directory = (
        Path("build")
        / "benchmarks"
        / f"run-{timestamp}"
    )
    directory.mkdir(parents=True, exist_ok=False)

    report_path = directory / "results.json"

    git = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )

    report: dict[str, Any] = {
        "version": APP_VERSION,
        "timestamp": timestamp,
        "profile": args.profile,
        "benchmark_schema": 3,
        "trace_detail": "compact" if args.compact else "full",
        "metadata": collect_metadata(),
        "workload": {
            "points": points,
            "actions": actions,
            "progress_updates": updates,
            "cycles": cycles,
            "resolution": [WIDTH, HEIGHT],
            "geometry_seed": SEED,
        },
        "benchmark_type": args.benchmark,
        "requested_backend": requested_backend,
        "requested_scheduler": requested_scheduler,
        "nominal_duration_seconds": nominal_duration,
        "entropy_seed": str(entropy_seed),
        "entropy_seed_policy": "random" if args.entropy_seed is None else "fixed",
        "timeout_seconds": timeout,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "git_commit": git.stdout.strip(),
        "status": "RUNNING",
        "results": [],
    }

    save_report(report_path, report)

    print("=" * 64)
    print(f"AUTOPRESS PERFORMANCE LAB | {APP_VERSION}")
    print("=" * 64)
    print(f"Profile: {args.profile.upper()}")
    print(f"Benchmark: {args.benchmark.upper()}")
    print(f"Renderer: {requested_backend or 'N/A'}")
    print(f"Entropy seed: {entropy_seed}")
    print(f"Scenarios: {len(patterns)}")
    print(f"Timeout per scenario: {timeout}s")
    print(f"Output: {directory}")
    print("=" * 64, flush=True)

    suite_started = perf_counter()

    for number, pattern in enumerate(patterns, 1):
        print(
            f"\n[{number}/{len(patterns)}] {pattern.upper()}",
            flush=True,
        )

        started = perf_counter()
        log_path = directory / f"{pattern}.log"

        source = directory / f"{pattern}.json"

        result: dict[str, Any] = {
            "pattern": pattern,
            "status": "RUNNING",
            "log": log_path.name,
        }

        report["results"].append(result)
        save_report(report_path, report)

        try:
            with log_path.open("w", encoding="utf-8") as log:
                process = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "scripts.benchmark_scenario",
                        "--benchmark",
                        args.benchmark,
                        "--profile",
                        args.profile,
                        "--pattern",
                        pattern,
                        "--renderer",
                        args.renderer,
                        "--scheduler",
                        args.scheduler,
                        "--entropy-seed",
                        str(entropy_seed),
                        "--output",
                        str(source.resolve()),
                        *(["--compact"] if args.compact else []),
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                    check=False,
                )

            result["exit_code"] = process.returncode

            if process.returncode == 0 and source.exists():
                data = json.loads(
                    source.read_text(encoding="utf-8")
                )

                result["metrics"] = data["results"][0]
                metrics = result["metrics"]

                if metrics["benchmark_schema"] != 3:
                    raise RuntimeError("Benchmark schema mismatch")
                if metrics["benchmark_type"] != args.benchmark:
                    raise RuntimeError("Benchmark type mismatch")
                if metrics["requested_backend"] != requested_backend:
                    raise RuntimeError("Renderer configuration mismatch")
                if metrics["requested_scheduler"] != report["requested_scheduler"]:
                    raise RuntimeError("Scheduler configuration mismatch")
                if metrics["entropy_seed"] != str(entropy_seed):
                    raise RuntimeError("Entropy seed mismatch")
                metrics["entropy_seed_policy"] = report["entropy_seed_policy"]
                result["status"] = (
                    "PASS"
                    if result["metrics"]["correctness"] == "PASS"
                    else "FAIL"
                )

            else:
                result["status"] = "FAIL"

        except subprocess.TimeoutExpired:
            result["status"] = "TIMEOUT"

        except KeyboardInterrupt:
            result["status"] = "INTERRUPTED"
            report["status"] = "INTERRUPTED"
            result["elapsed_seconds"] = round(
                perf_counter() - started, 3
            )
            save_report(report_path, report)
            print(f"\nPartial report: {report_path}")
            return 130

        except Exception as error:
            result["status"] = "ERROR"
            result["error"] = str(error)

        result["elapsed_seconds"] = round(
            perf_counter() - started, 3
        )

        save_report(report_path, report)

        print(
            f"  {result['status']} | "
            f"{result['elapsed_seconds']:.2f}s",
            flush=True,
        )

    passed = sum(
        item["status"] == "PASS"
        for item in report["results"]
    )

    report["elapsed_seconds"] = round(
        perf_counter() - suite_started, 3
    )

    report["status"] = (
        "PASS" if passed == len(patterns) else "FAIL"
    )

    save_report(report_path, report)

    print("\n" + "=" * 64)
    print("BENCHMARK SUMMARY")
    print("=" * 64)

    for item in report["results"]:
        print(
            f"{item['pattern']:<20}"
            f"{item['status']:<15}"
            f"{item['elapsed_seconds']:>10.2f}s"
        )

    print("-" * 64)
    print(f"Passed: {passed}/{len(patterns)}")
    print(f"Total: {report['elapsed_seconds']:.2f}s")
    print(f"Result: {report['status']}")
    print(f"Report: {report_path}")
    print("=" * 64)

    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
