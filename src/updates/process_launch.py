import os
import subprocess
import sys
from pathlib import Path

from src.updates.security import UpdateSecurityError


def independent_environment() -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("_PYI_")
        and key.upper()
        not in (
            "PYTHONPATH",
            "PYTHONHOME",
            "_MEIPASS2",
        )
    }

    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"

    return environment


def launch_independent(
    executable: Path,
    arguments: tuple[str, ...] = (),
) -> subprocess.Popen[bytes]:
    if not getattr(sys, "frozen", False):
        raise UpdateSecurityError("Independent executable launch requires packaged application")

    if not executable.is_absolute():
        raise UpdateSecurityError("Executable path must be absolute")

    if executable.suffix.lower() != ".exe":
        raise UpdateSecurityError("Invalid executable extension")

    return subprocess.Popen(
        [str(executable), *arguments],
        cwd=str(executable.parent),
        env=independent_environment(),
        shell=False,
        close_fds=True,
    )
