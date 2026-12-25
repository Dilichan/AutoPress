from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic

import pytest

from src.rendering.cpu_renderer import CpuRenderer, RenderCancelled
from src.rendering.protocol import RenderRequest


def make_request(
    count: int = 100,
    repeated: bool = False,
) -> RenderRequest:
    points = (
        ((100.0, 100.0),) * count
        if repeated
        else tuple((float(i % 800), float(i % 600)) for i in range(count))
    )

    return RenderRequest(
        request_id=1,
        width=800,
        height=600,
        pixel_ratio=1.0,
        points=points,
    )


class ControlledCpu(CpuRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.started = Event()
        self.release = Event()
        self.checks = 0

    def _check_cancelled(self) -> None:
        self.checks += 1

        if self.checks == 5:
            self.started.set()

            if not self.release.wait(5):
                raise TimeoutError("Test synchronization timeout")

        super()._check_cancelled()


@pytest.mark.parametrize("count", [0, 1, 1000, 1000000])
def test_cancel_before_render(count: int) -> None:
    renderer = CpuRenderer()
    request = make_request(count, repeated=True)

    renderer.cancel()

    with pytest.raises(RenderCancelled):
        renderer.render(request)


def test_cancel_is_idempotent() -> None:
    renderer = CpuRenderer()

    for _ in range(100):
        renderer.cancel()

    with pytest.raises(RenderCancelled):
        renderer.render(make_request())


def test_cancel_is_permanent() -> None:
    renderer = CpuRenderer()
    renderer.cancel()

    for _ in range(10):
        with pytest.raises(RenderCancelled):
            renderer.render(make_request())


def test_independent_renderers() -> None:
    first = CpuRenderer()
    second = CpuRenderer()

    first.cancel()

    with pytest.raises(RenderCancelled):
        first.render(make_request())

    assert second.render(make_request()).success


@pytest.mark.parametrize("count", [1000, 100000, 1000000])
@pytest.mark.parametrize("repeated", [False, True])
def test_cancel_active_render(
    count: int,
    repeated: bool,
) -> None:
    renderer = ControlledCpu()
    request = make_request(count, repeated)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(renderer.render, request)

        try:
            assert renderer.started.wait(5)

            started = monotonic()
            renderer.cancel()
            renderer.release.set()

            with pytest.raises(RenderCancelled):
                future.result(timeout=5)

            assert monotonic() - started < 2

        finally:
            renderer.cancel()
            renderer.release.set()


def test_concurrent_cancellation() -> None:
    renderer = ControlledCpu()
    request = make_request(1000000, repeated=True)

    with ThreadPoolExecutor(max_workers=5) as executor:
        render = executor.submit(renderer.render, request)

        try:
            assert renderer.started.wait(5)

            cancellations = [executor.submit(renderer.cancel) for _ in range(4)]

            for future in cancellations:
                future.result(timeout=5)

            renderer.release.set()

            with pytest.raises(RenderCancelled):
                render.result(timeout=5)

        finally:
            renderer.cancel()
            renderer.release.set()


def test_normal_render_after_other_renderer_cancelled() -> None:
    renderer = CpuRenderer()
    renderer.cancel()

    fresh = CpuRenderer()
    request = make_request(1000)

    first = fresh.render(request)
    second = fresh.render(request)

    assert first.success
    assert second.success
    assert first.pixels == second.pixels
