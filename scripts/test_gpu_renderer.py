from random import Random
from time import perf_counter

from PySide6.QtGui import QGuiApplication

from src.rendering.gpu_renderer import GpuRenderer
from src.rendering.protocol import RenderRequest


def main() -> None:
    app = QGuiApplication([])
    renderer = GpuRenderer()
    passed = 0

    def check(
        name: str,
        points: tuple[tuple[float, float], ...],
        width: int = 1280,
        height: int = 720,
        ratio: float = 1.0,
        visible: bool = True,
    ) -> None:
        nonlocal passed

        request = RenderRequest(
            request_id=passed + 1,
            width=width,
            height=height,
            pixel_ratio=ratio,
            points=points,
        )

        tick = perf_counter()
        result = renderer.render(request)
        elapsed = (perf_counter() - tick) * 1000

        assert result.success
        assert result.request_id == request.request_id
        assert result.width == request.physical_width
        assert result.height == request.physical_height
        assert len(result.pixels) == result.width * result.height * 4

        alpha = result.pixels[3::4]
        visible_pixels = len(alpha) - alpha.count(0)

        assert bool(visible_pixels) == visible, name

        print(
            f"{name:24} | "
            f"{result.width:4}x{result.height:<4} | "
            f"{elapsed:9.2f} ms | "
            f"Visible: {visible_pixels:9} | PASS"
        )

        passed += 1

    try:
        check("Empty", (), visible=False)

        check(
            "Single point",
            ((100.0, 100.0),),
            visible=False,
        )

        check(
            "Repeated points",
            ((100.0, 100.0),) * 1000,
            visible=False,
        )

        check(
            "Outside framebuffer",
            ((-500.0, -500.0), (-100.0, -100.0)),
            visible=False,
        )

        check(
            "Clipped segment",
            ((-500.0, 200.0), (1800.0, 200.0)),
        )

        line = ((100.0, 100.0), (1100.0, 100.0))

        for ratio in (1.0, 1.25, 1.5, 1.75, 2.0):
            check(f"DPI {ratio:.2f}", line, ratio=ratio)

        check(
            "Fractional coordinates",
            ((100.125, 100.75), (1100.625, 300.25)),
        )

        check(
            "Sharp turns",
            (
                (100.0, 100.0),
                (500.0, 100.0),
                (300.0, 300.0),
                (700.0, 300.0),
                (100.0, 100.0),
            ),
        )

        rng = Random(42)

        for count in (1000, 10000, 100000):
            points = tuple(
                (
                    float(rng.randrange(2560)),
                    float(rng.randrange(1440)),
                )
                for _ in range(count)
            )

            check(
                f"Scatter {count}",
                points,
                width=2560,
                height=1440,
            )

        check("Reuse after load", line)
        check("Empty after load", (), visible=False)
        check("Render after empty", line)

        print(f"\\nGPU functional validation: {passed}/18 PASS")

    finally:
        renderer.close()
        renderer.close()
        app.quit()

    try:
        renderer.render(
            RenderRequest(999, 1280, 720, 1.0, line)
        )
    except RuntimeError as error:
        assert str(error) == "Renderer closed"
        print("Closed renderer protection: PASS")
    else:
        raise AssertionError("Closed renderer accepted request")


if __name__ == "__main__":
    main()
