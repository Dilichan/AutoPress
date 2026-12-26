from dataclasses import dataclass
from threading import Lock
from time import perf_counter_ns

from src.rendering.manager import RenderManager, RenderResult
from src.rendering.protocol import RenderRequest


@dataclass(frozen=True, slots=True)
class RenderSample:
    request_id: int
    points: int
    width: int
    height: int
    pixel_ratio: float
    elapsed_ms: float
    backend: str | None
    fallback_reason: str | None
    error: str | None


class MeasuredRenderManager(RenderManager):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._samples: list[RenderSample] = []
        self._samples_lock = Lock()

    def samples(self) -> tuple[RenderSample, ...]:
        with self._samples_lock:
            return tuple(self._samples)

    @property
    def gpu_worker_pid(self) -> int | None:
        process = self._gpu._process
        return process.pid if process is not None else None

    def render(self, request: RenderRequest) -> RenderResult:
        started = perf_counter_ns()
        result: RenderResult | None = None
        error: str | None = None

        try:
            result = super().render(request)
            return result
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            elapsed = (perf_counter_ns() - started) / 1e6

            sample = RenderSample(
                request_id=request.request_id,
                points=len(request.points),
                width=request.width,
                height=request.height,
                pixel_ratio=request.pixel_ratio,
                elapsed_ms=elapsed,
                backend=result.backend.value if result else None,
                fallback_reason=result.fallback_reason if result else None,
                error=error,
            )

            with self._samples_lock:
                self._samples.append(sample)
