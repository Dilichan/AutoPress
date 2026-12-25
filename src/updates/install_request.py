import subprocess
import sys
from pathlib import Path

from src.updates.helper_launcher import launch_update_helper
from src.updates.helper_ready import (
    approval_event_id,
    create_ready_event,
    signal_ready,
    wait_until_ready,
)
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

    transaction_id = transaction.transaction_id
    approval_id = approval_event_id(transaction_id)

    with create_ready_event(transaction_id) as ready:
        with create_ready_event(approval_id):
            process = launch_update_helper(transaction_id)

            if not wait_until_ready(ready, timeout_ms=30000):
                raise TimeoutError("Update helper readiness timed out")

            if process.poll() is not None:
                raise UpdateSecurityError("Update helper exited prematurely")

            signal_ready(approval_id)
            return process
