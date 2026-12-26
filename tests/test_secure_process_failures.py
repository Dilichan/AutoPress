import gc
import sys

import pytest

from src.rendering import secure_process
from src.rendering.secure_process import SecureProcess
from tests.test_secure_process_resources import handle_count


@pytest.mark.parametrize(
    "stage",
    ["update", "create", "in_job", "resume"],
)
def test_initialization_failure(
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
) -> None:
    def fail(*args: object) -> int:
        raise OSError(f"Injected failure: {stage}")

    monkeypatch.setattr(secure_process, stage, fail)

    def operation() -> None:
        with pytest.raises(OSError, match="Injected failure"):
            SecureProcess(
                [
                    sys.executable,
                    "-c",
                    "import time; time.sleep(60)",
                ]
            )

    for _ in range(5):
        operation()

    gc.collect()
    before = handle_count()

    for _ in range(50):
        operation()

    gc.collect()
    after = handle_count()

    print(f"Failure at {stage}: before={before}, after={after}, delta={after - before:+d}")

    assert after <= before
