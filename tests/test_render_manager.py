import pytest

from src.rendering.client import GpuClient
from src.rendering.cpu_renderer import CpuRenderer
from src.rendering.manager import (
    AUTO_GPU_THRESHOLD,
    RenderBackend,
    RenderManager,
    RenderMode,
)
from src.rendering.protocol import MAX_POINTS, LocalRenderRequest, RenderRequest, RenderResponse


def response(request: RenderRequest) -> RenderResponse:
    return RenderResponse(
        request_id=request.request_id,
        width=request.physical_width,
        height=request.physical_height,
        pixels=bytes(
            request.physical_width
            * request.physical_height
            * 4
        ),
    )


class FakeGpu(GpuClient):
    def __init__(self, error: Exception | None = None) -> None:
        super().__init__()
        self.calls = 0
        self.close_calls = 0
        self.error = error

    def render(self, request: RenderRequest) -> RenderResponse:
        self.calls += 1

        if self.error is not None:
            raise self.error

        return response(request)

    def close(self) -> None:
        self.close_calls += 1
        super().close()


class FakeCpu(CpuRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def render(self, request: RenderRequest) -> RenderResponse:
        self.calls += 1
        return response(request)


def request(count: int) -> RenderRequest:
    return RenderRequest(
        request_id=1,
        width=32,
        height=32,
        pixel_ratio=1.0,
        points=tuple(
            (float(i % 32), float(i % 31))
            for i in range(count)
        ),
    )


@pytest.fixture
def renderers() -> tuple[FakeGpu, FakeCpu]:
    return FakeGpu(), FakeCpu()


@pytest.mark.parametrize(
    ("mode", "count", "expected"),
    [
        (RenderMode.AUTO, 0, RenderBackend.CPU),
        (RenderMode.AUTO, 1, RenderBackend.CPU),
        (RenderMode.AUTO, 2, RenderBackend.CPU),
        (
            RenderMode.AUTO,
            AUTO_GPU_THRESHOLD - 1,
            RenderBackend.CPU,
        ),
        (
            RenderMode.AUTO,
            AUTO_GPU_THRESHOLD,
            RenderBackend.GPU,
        ),
        (
            RenderMode.AUTO,
            AUTO_GPU_THRESHOLD + 1,
            RenderBackend.GPU,
        ),
        (RenderMode.CPU, 10000, RenderBackend.CPU),
        (RenderMode.GPU, 0, RenderBackend.CPU),
        (RenderMode.GPU, 1, RenderBackend.CPU),
        (RenderMode.GPU, 2, RenderBackend.GPU),
    ],
)
def test_backend_selection(
    renderers: tuple[FakeGpu, FakeCpu],
    mode: RenderMode,
    count: int,
    expected: RenderBackend,
) -> None:
    gpu, cpu = renderers
    manager = RenderManager(mode, gpu, cpu)

    try:
        result = manager.render(request(count))

        assert result.backend == expected
        assert result.response.success
        assert result.fallback_reason is None
        assert gpu.calls == int(expected == RenderBackend.GPU)
        assert cpu.calls == int(expected == RenderBackend.CPU)
    finally:
        manager.close()


@pytest.mark.parametrize("mode", [RenderMode.AUTO, RenderMode.GPU])
def test_oversized_local_trajectory_does_not_disable_gpu(
    renderers: tuple[FakeGpu, FakeCpu], mode: RenderMode,
) -> None:
    gpu, cpu = renderers
    manager = RenderManager(mode, gpu, cpu)
    oversized = LocalRenderRequest(1, 32, 32, 1.0, ((0.0, 0.0),) * (MAX_POINTS + 1))

    try:
        result = manager.render(oversized)
        assert result.backend is RenderBackend.CPU
        assert result.fallback_reason == "Trajectory exceeds GPU point limit"
        assert cpu.calls == 1 and gpu.calls == 0

        result = manager.render(request(AUTO_GPU_THRESHOLD))
        assert result.backend is RenderBackend.GPU
        assert result.fallback_reason is None
    finally:
        manager.close()


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("OpenGL unavailable"),
        TimeoutError("GPU timeout"),
        EOFError("Worker disconnected"),
        OSError("Worker startup failed"),
        ValueError("Invalid response"),
    ],
)
def test_gpu_failure_fallback(error: Exception) -> None:
    gpu = FakeGpu(error)
    cpu = FakeCpu()
    manager = RenderManager(RenderMode.GPU, gpu, cpu)

    try:
        result = manager.render(request(100))

        assert result.backend == RenderBackend.CPU
        assert result.response.success
        assert result.fallback_reason is not None
        assert str(error) in result.fallback_reason
        assert not manager.gpu_available

        second = manager.render(request(100))

        assert second.backend == RenderBackend.CPU
        assert second.fallback_reason == result.fallback_reason
        assert gpu.calls == 1
        assert cpu.calls == 2
    finally:
        manager.close()


def test_mode_switching(
    renderers: tuple[FakeGpu, FakeCpu],
) -> None:
    gpu, cpu = renderers
    manager = RenderManager(RenderMode.CPU, gpu, cpu)

    try:
        workload = request(100)

        assert manager.render(workload).backend == RenderBackend.CPU

        manager.set_mode(RenderMode.GPU)
        assert manager.render(workload).backend == RenderBackend.GPU

        manager.set_mode(RenderMode.AUTO)
        assert manager.render(workload).backend == RenderBackend.CPU

        assert gpu.calls == 1
        assert cpu.calls == 2
    finally:
        manager.close()


def test_failure_persists_after_mode_switch() -> None:
    gpu = FakeGpu(RuntimeError("GPU failed"))
    cpu = FakeCpu()
    manager = RenderManager(RenderMode.GPU, gpu, cpu)

    try:
        workload = request(100)

        assert manager.render(workload).backend == RenderBackend.CPU

        manager.set_mode(RenderMode.CPU)
        manager.render(workload)

        manager.set_mode(RenderMode.GPU)
        result = manager.render(workload)

        assert result.backend == RenderBackend.CPU
        assert result.fallback_reason is not None
        assert gpu.calls == 1
        assert cpu.calls == 3
    finally:
        manager.close()


def test_close_is_idempotent(
    renderers: tuple[FakeGpu, FakeCpu],
) -> None:
    gpu, cpu = renderers
    manager = RenderManager(RenderMode.AUTO, gpu, cpu)

    manager.close()
    manager.close()

    assert gpu.close_calls == 1


def test_closed_manager_rejects_render(
    renderers: tuple[FakeGpu, FakeCpu],
) -> None:
    gpu, cpu = renderers
    manager = RenderManager(RenderMode.AUTO, gpu, cpu)
    manager.close()

    with pytest.raises(RuntimeError, match="closed"):
        manager.render(request(100))


def test_closed_manager_rejects_mode_change(
    renderers: tuple[FakeGpu, FakeCpu],
) -> None:
    gpu, cpu = renderers
    manager = RenderManager(RenderMode.AUTO, gpu, cpu)
    manager.close()

    with pytest.raises(RuntimeError, match="closed"):
        manager.set_mode(RenderMode.GPU)
