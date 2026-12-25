import logging
from dataclasses import dataclass
from enum import StrEnum
from threading import Lock

from src.rendering.client import GpuClient
from src.rendering.cpu_renderer import CpuRenderer
from src.rendering.protocol import MAX_POINTS, RenderRequest, RenderResponse

AUTO_GPU_THRESHOLD = 1000

logger = logging.getLogger("autopress")


class RenderMode(StrEnum):
    AUTO = "auto"
    CPU = "cpu"
    GPU = "gpu"


class RenderBackend(StrEnum):
    CPU = "cpu"
    GPU = "gpu"


@dataclass(frozen=True, slots=True)
class RenderResult:
    response: RenderResponse
    backend: RenderBackend
    fallback_reason: str | None = None


class RenderManager:
    def __init__(
        self,
        mode: RenderMode = RenderMode.AUTO,
        gpu: GpuClient | None = None,
        cpu: CpuRenderer | None = None,
    ) -> None:
        self._mode = mode
        self._gpu = gpu if gpu is not None else GpuClient()
        self._cpu = cpu if cpu is not None else CpuRenderer()
        self._lock = Lock()
        self._render_lock = Lock()
        self._closed = False
        self._gpu_failure: str | None = None

    @property
    def gpu_available(self) -> bool:
        return (
            not self._closed
            and self._gpu_failure is None
            and not self._gpu.failed
        )

    def set_mode(self, mode: RenderMode) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("Render manager closed")

            self._mode = mode

    def _prefer_gpu(self, request: RenderRequest) -> bool:
        if self._mode == RenderMode.CPU:
            return False

        if len(request.points) < 2:
            return False

        if self._mode == RenderMode.GPU:
            return True

        return len(request.points) >= AUTO_GPU_THRESHOLD

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Render manager closed")

    def render(self, request: RenderRequest) -> RenderResult:
        with self._render_lock:
            with self._lock:
                self._ensure_open()
                prefer_gpu = self._prefer_gpu(request)
                reason = None

                if prefer_gpu:
                    if len(request.points) > MAX_POINTS:
                        reason = "Trajectory exceeds GPU point limit"
                    elif not self.gpu_available:
                        reason = self._gpu_failure or "GPU client unavailable"

                use_gpu = prefer_gpu and reason is None

            if use_gpu:
                try:
                    response = self._gpu.render(request)
                except Exception as error:
                    with self._lock:
                        self._ensure_open()

                        reason = f"{type(error).__name__}: {error}"
                        self._gpu_failure = reason

                    logger.warning(
                        "GPU disabled for current session: %s",
                        reason,
                    )
                else:
                    with self._lock:
                        self._ensure_open()

                        return RenderResult(
                            response=response,
                            backend=RenderBackend.GPU,
                        )

            with self._lock:
                self._ensure_open()

            response = self._cpu.render(request)

            with self._lock:
                self._ensure_open()

                return RenderResult(
                    response=response,
                    backend=RenderBackend.CPU,
                    fallback_reason=reason,
                )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return

            self._closed = True
            self._cpu.cancel()

        self._gpu.close()
