import json
import platform
import subprocess
from typing import Any

import PySide6
from PySide6.QtCore import qVersion


def git_value(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        check=True,
    )
    return result.stdout.rstrip("\r\n")


def collect_git() -> dict[str, Any]:
    try:
        status = git_value("status", "--porcelain")

        return {
            "commit": git_value("rev-parse", "HEAD"),
            "branch": git_value("branch", "--show-current"),
            "dirty": bool(status),
            "changes": status.splitlines(),
        }
    except (OSError, subprocess.SubprocessError) as error:
        return {"error": str(error)}


def collect_hardware() -> dict[str, Any]:
    command = """
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $result = @{
        processors = @(Get-CimInstance Win32_Processor |
            Select-Object Name, NumberOfCores, NumberOfLogicalProcessors)
        graphics = @(Get-CimInstance Win32_VideoController |
            Select-Object Name, DriverVersion)
        memory_bytes = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
        os = (Get-CimInstance Win32_OperatingSystem |
            Select-Object Caption, Version, BuildNumber)
    }
    $result | ConvertTo-Json -Depth 5 -Compress
    """

    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                command,
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=30,
            check=True,
        )

        data: dict[str, Any] = json.loads(result.stdout)
        return data

    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return {"error": str(error)}


def collect_metadata() -> dict[str, Any]:
    return {
        "metadata_schema": 1,
        "git": collect_git(),
        "hardware": collect_hardware(),
        "runtime": {
            "platform": platform.platform(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "pyside6": PySide6.__version__,
            "qt": qVersion(),
        },
        "measurement_scope": {
            "cpu": "benchmark_process_only",
            "memory": "benchmark_process_only",
            "gpu_worker_resources_included": False,
            "resource_samples": "benchmark_process_and_gpu_process_tree_reported_separately",
        },
    }
