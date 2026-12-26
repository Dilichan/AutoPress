import subprocess
import sys

from scripts.benchmark_resources import sample_resources


def test_sample_resources_for_benchmark_and_child() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.buffer.read()"],
        stdin=subprocess.PIPE,
    ) as process:
        assert process.stdin is not None
        try:
            sample = sample_resources(process.pid)
            parent = sample["benchmark_process"]
            worker = sample["gpu_worker"]
            assert isinstance(parent, dict)
            assert isinstance(worker, dict)
            assert worker["pid"] == process.pid
            for resources in (parent, worker):
                assert resources["threads"] > 0
                assert resources["handles"] > 0
                assert resources["peak_working_set_mb"] >= resources["working_set_mb"] > 0
                assert resources["peak_commit_mb"] >= resources["commit_mb"] > 0
        finally:
            process.stdin.close()


def test_sample_resources_includes_process_descendants() -> None:
    child_code = (
        "import subprocess, sys; "
        "with_child = subprocess.Popen([sys.executable, '-c', "
        "'import sys; sys.stdin.buffer.read()'], "
        "stdin=subprocess.PIPE); print(with_child.pid, flush=True); "
        "sys.stdin.buffer.read(); with_child.communicate()"
    )
    with subprocess.Popen(
        [sys.executable, "-c", child_code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        try:
            descendant = int(process.stdout.readline())
            worker = sample_resources(process.pid)["gpu_worker"]
            assert isinstance(worker, dict)
            assert descendant in {sample["pid"] for sample in worker["processes"]}
            assert worker["tree_totals"]["handles"] > worker["handles"]
        finally:
            process.stdin.close()
