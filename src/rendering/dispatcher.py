from dataclasses import dataclass
from threading import Condition, Lock, Thread
from time import monotonic

from src.rendering.manager import RenderManager, RenderResult
from src.rendering.protocol import RenderRequest


@dataclass(frozen=True, slots=True)
class RenderCompletion:
    generation: int
    result: RenderResult | None = None
    error: str | None = None


class RenderDispatcher:
    def __init__(
        self,
        manager: RenderManager | None = None,
    ) -> None:
        self._manager = (
            manager if manager is not None else RenderManager()
        )

        self._condition = Condition()
        self._generation = 0
        self._pending: tuple[int, RenderRequest] | None = None
        self._completed: RenderCompletion | None = None
        self._closed = False
        self._shutdown_thread: Thread | None = None
        self._shutdown_lock = Lock()
        self._shutdown_attempted = False
        self._shutdown_error: str | None = None
        self._busy = False

        self._thread = Thread(
            target=self._run,
            name="render-dispatcher",
            daemon=True,
        )

        self._thread.start()

    @property
    def busy(self) -> bool:
        with self._condition:
            return self._busy or self._pending is not None

    def submit(self, request: RenderRequest) -> int:
        with self._condition:
            if self._closed:
                raise RuntimeError("Render dispatcher closed")

            self._generation += 1
            generation = self._generation

            self._pending = (generation, request)
            self._completed = None

            self._condition.notify()

            return generation

    def invalidate(self) -> None:
        with self._condition:
            self._generation += 1
            self._pending = None
            self._completed = None

    def poll(self) -> RenderCompletion | None:
        with self._condition:
            completion = self._completed
            self._completed = None

            return completion

    def _run(self) -> None:
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(
                        lambda: self._closed
                        or self._pending is not None
                    )

                    if self._closed:
                        return

                    pending = self._pending
                    self._pending = None

                    assert pending is not None

                    generation, request = pending
                    self._busy = True

                try:
                    result = self._manager.render(request)

                    completion = RenderCompletion(
                        generation=generation,
                        result=result,
                    )

                except Exception as error:
                    completion = RenderCompletion(
                        generation=generation,
                        error=f"{type(error).__name__}: {error}",
                    )

                with self._condition:
                    self._busy = False

                    if (
                        not self._closed
                        and generation == self._generation
                    ):
                        self._completed = completion

                del completion
                del request
                del pending

                if "result" in locals():
                    del result

        finally:
            self._shutdown_manager()

    @property
    def shutdown_error(self) -> str | None:
        with self._condition:
            return self._shutdown_error

    def _shutdown_manager(self) -> None:
        with self._shutdown_lock:
            if self._shutdown_attempted:
                return

            self._shutdown_attempted = True

            try:
                self._manager.close()
            except Exception as error:
                with self._condition:
                    self._shutdown_error = (
                        f"{type(error).__name__}: {error}"
                    )

    def close(self, timeout: float = 0.0) -> bool:
        if timeout < 0:
            raise ValueError("Invalid shutdown timeout")

        with self._condition:
            self._closed = True
            self._generation += 1
            self._pending = None
            self._completed = None
            self._condition.notify_all()

            if self._shutdown_thread is None:
                self._shutdown_thread = Thread(
                    target=self._shutdown_manager,
                    name="render-shutdown",
                    daemon=True,
                )
                self._shutdown_thread.start()

            shutdown_thread = self._shutdown_thread

        deadline = monotonic() + timeout

        shutdown_thread.join(timeout=timeout)
        self._thread.join(
            timeout=max(0.0, deadline - monotonic()),
        )

        return (
            not shutdown_thread.is_alive()
            and not self._thread.is_alive()
            and self.shutdown_error is None
        )
