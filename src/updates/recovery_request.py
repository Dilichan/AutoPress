import subprocess

from src.updates.helper_ready import (
    approval_event_id,
    create_ready_event,
    signal_ready,
    wait_until_ready,
)
from src.updates.recovery_launcher import launch_recovery_helper
from src.updates.security import UpdateSecurityError


def request_recovery(
    transaction_id: str,
) -> subprocess.Popen[bytes]:
    approval_id = approval_event_id(transaction_id)

    with create_ready_event(transaction_id) as ready:
        with create_ready_event(approval_id):
            process = launch_recovery_helper(transaction_id)

            if not wait_until_ready(ready, timeout_ms=30000):
                raise TimeoutError("Recovery helper readiness timed out")

            if process.poll() is not None:
                raise UpdateSecurityError("Recovery helper exited prematurely")

            signal_ready(approval_id)

            return process
