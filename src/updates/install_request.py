import subprocess
import sys
from pathlib import Path

from src.updates.helper_launcher import launch_update_helper
from src.updates.installer import prepare_installation
from src.updates.security import UpdateSecurityError
from src.version import APP_VERSION


def request_installation(
    package: Path,
    target_version: str,
) -> subprocess.Popen[bytes]:
    if not getattr(sys, "frozen", False):
        raise UpdateSecurityError("Packaged application required")

    transaction = prepare_installation(
        Path(sys.executable),
        package.name,
        APP_VERSION,
        target_version,
    )

    return launch_update_helper(transaction.transaction_id)
