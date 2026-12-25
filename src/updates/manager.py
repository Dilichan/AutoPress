import logging
from collections.abc import Callable
from dataclasses import dataclass
from queue import Empty, Queue
from threading import Thread
from time import monotonic

from src.updates.github_client import GitHubClient
from src.updates.models import ReleaseInfo

STARTUP_DELAY = 60
CHECK_INTERVAL = 6 * 60 * 60
RETRY_INTERVAL = 15 * 60

logger = logging.getLogger("autopress.updates")


@dataclass(frozen=True, slots=True)
class CheckResult:
    release: ReleaseInfo | None = None
    error: str | None = None
    manual: bool = False


class UpdateManager:
    def __init__(
        self,
        current_version: str,
        enabled: bool = True,
        client: GitHubClient | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.current_version = current_version
        self.enabled = enabled
        self.client = client or GitHubClient()
        self._clock = clock
        self._next_check = clock() + STARTUP_DELAY
        self._worker: Thread | None = None
        self._results: Queue[CheckResult] = Queue()
        self._pending: CheckResult | None = None
        self._closed = False

    @property
    def busy(self) -> bool:
        return self._worker is not None

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled

        if enabled:
            self._next_check = self._clock() + STARTUP_DELAY
        elif self._pending is not None and not self._pending.manual:
            self._pending = None

    def request_check(
        self,
        idle: bool,
        manual: bool = False,
    ) -> bool:
        if self._closed or self.busy or not idle:
            return False

        if self._pending is not None:
            return False

        if not manual:
            if not self.enabled:
                return False

            if self._clock() < self._next_check:
                return False

        def run() -> None:
            try:
                release = self.client.check(self.current_version)
                result = CheckResult(
                    release=release,
                    manual=manual,
                )
            except Exception as error:
                logger.warning("Update check failed: %s", error)
                result = CheckResult(
                    error=str(error),
                    manual=manual,
                )

            self._results.put(result)

        self._worker = Thread(
            target=run,
            name="UpdateCheck",
            daemon=True,
        )

        self._worker.start()
        return True

    def poll(self, idle: bool) -> CheckResult | None:
        if self._closed:
            return None

        if self._worker is not None and not self._worker.is_alive():
            self._worker.join()
            self._worker = None

            try:
                result = self._results.get_nowait()
            except Empty:
                result = CheckResult(error="Update worker returned no result")

            interval = RETRY_INTERVAL if result.error else CHECK_INTERVAL
            self._next_check = self._clock() + interval

            if self.enabled or result.manual:
                self._pending = result

        if not idle:
            return None

        pending = self._pending
        self._pending = None

        return pending

    def close(self) -> None:
        self._closed = True
        self._pending = None
