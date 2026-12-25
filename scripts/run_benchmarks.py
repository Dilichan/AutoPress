import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from scripts.benchmark_scenario import PATTERNS
from src.version import APP_VERSION

TIMEOUTS = {
    "standard": 180,
    "heavy": 600,
    "extreme": 1800,
}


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
    parser.add_argument("--timeout", type=int)
    args = parser.parse_args()

    timeout = args.timeout or TIMEOUTS[args.profile]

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

    patterns = (
        PATTERNS
        if args.pattern == "all"
        else (args.pattern,)
    )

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

        source = (
            Path("build")
            / "benchmarks"
            / f"scenario-{APP_VERSION}-{args.profile}-{pattern}.json"
        )

        source.unlink(missing_ok=True)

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
                        "--profile",
                        args.profile,
                        "--pattern",
                        pattern,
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
