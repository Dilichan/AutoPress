from collections import OrderedDict
from threading import Condition, Lock, Thread
from time import monotonic

from src.rendering.dispatcher import RenderCompletion
from src.rendering.manager import RenderManager
from src.rendering.protocol import RenderRequest


class MultiRenderDispatcher:
    def __init__(
        self,
        manager: RenderManager | None = None,
        max_channels: int = 32,
    ) -> None:
        if max_channels <= 0:
            raise ValueError("Invalid channel limit")

        self._manager = (
            manager if manager is not None else RenderManager()
        )
        self._max_channels = max_channels
        self._condition = Condition()
        self._sequence = 0
        self._channels: dict[int, int] = {}
        self._pending: OrderedDict[
            int, tuple[int, RenderRequest]
        ] = OrderedDict()
        self._completed: dict[int, RenderCompletion] = {}
        self._closed = False
        self._shutdown_thread: Thread | None = None
        self._shutdown_lock = Lock()
        self._shutdown_attempted = False
        self._shutdown_error: str | None = None
        self._active: int | None = None

        self._thread = Thread(
            target=self._run,
            name="multi-render-dispatcher",
            daemon=True,
        )
        self._thread.start()

    def register(self) -> int:
        with self._condition:
            if self._closed:
                raise RuntimeError("Dispatcher closed")

            if len(self._channels) >= self._max_channels:
                raise RuntimeError("Render channel limit reached")

            self._sequence += 1
            channel = self._sequence
            self._channels[channel] = 0

            return channel

    def unregister(self, channel: int) -> None:
        with self._condition:
            self._channels.pop(channel, None)
            self._pending.pop(channel, None)
            self._completed.pop(channel, None)

    def submit(
        self,
        channel: int,
        request: RenderRequest,
    ) -> int:
        with self._condition:
            if self._closed:
                raise RuntimeError("Dispatcher closed")

            if channel not in self._channels:
                raise KeyError("Unknown render channel")

            self._sequence += 1
            generation = self._sequence

            self._channels[channel] = generation
            self._pending[channel] = (generation, request)
            self._completed.pop(channel, None)

            self._condition.notify()

            return generation

    def invalidate(self, channel: int) -> None:
        with self._condition:
            if channel not in self._channels:
                return

            self._sequence += 1
            self._channels[channel] = self._sequence
            self._pending.pop(channel, None)
            self._completed.pop(channel, None)

    def poll(self, channel: int) -> RenderCompletion | None:
        with self._condition:
            return self._completed.pop(channel, None)

    def busy(self, channel: int) -> bool:
        with self._condition:
            return (
                self._active == channel
                or channel in self._pending
            )

    def _execute(
        self,
        generation: int,
        request: RenderRequest,
    ) -> RenderCompletion:
        try:
            return RenderCompletion(
                generation=generation,
                result=self._manager.render(request),
            )
        except Exception as error:
            return RenderCompletion(
                generation=generation,
                error=f"{type(error).__name__}: {error}",
            )

    def _run(self) -> None:
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(
                        lambda: self._closed or bool(self._pending)
                    )

                    if self._closed:
                        return

                    channel, pending = self._pending.popitem(
                        last=False
                    )
                    generation, request = pending
                    self._active = channel

                completion = self._execute(
                    generation,
                    request,
                )

                with self._condition:
                    self._active = None

                    if (
                        not self._closed
                        and self._channels.get(channel) == generation
                    ):
                        self._completed[channel] = completion

                del completion
                del request
                del pending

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
            self._channels.clear()
            self._pending.clear()
            self._completed.clear()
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
