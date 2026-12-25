from copy import deepcopy

from scripts.report_benchmarks import Data, compatibility_key


def test_comparisons_require_matching_workload_and_measurements() -> None:
    report: Data = {
        "benchmark_schema": 3,
        "benchmark_type": "combined",
        "profile": "standard",
        "requested_backend": "gpu",
        "entropy_seed": "42",
        "workload": {"points": 10000, "resolution": [2560, 1440], "cycles": 5},
        "metadata": {
            "hardware": {"graphics": [{"DriverVersion": "1.0"}]},
            "git": {"dirty": False},
            "runtime": {"qt": "6.12.1"},
        },
    }
    result = {"pattern": "mixed_input", "status": "PASS"}
    metrics = {"display": {"logical_dpi_y": 96, "pixel_ratio": 1.5}}
    cycles = [{"fingerprint": "deterministic"}]
    samples = [{"width": 2560, "height": 1440, "pixel_ratio": 1.5}]

    expected = compatibility_key(report, result, metrics, cycles, samples)
    assert expected is not None

    cpu_report = {**report, "requested_backend": "cpu", "requested_scheduler": "event"}
    assert compatibility_key(cpu_report, result, metrics, cycles, samples) == expected
    different_seed = {**report, "entropy_seed": "1"}
    assert compatibility_key(different_seed, result, metrics, cycles, samples) != expected
    assert compatibility_key(report, result, {}, cycles, samples) is None
    assert compatibility_key(report, result, metrics, [], samples) is None

    dirty = deepcopy(report)
    dirty["metadata"]["git"]["dirty"] = True
    assert compatibility_key(dirty, result, metrics, cycles, samples) is None
