from time import perf_counter

from PySide6.QtGui import QGuiApplication

from src.rendering.cpu_renderer import CpuRenderer
from src.rendering.gpu_renderer import GpuRenderer
from src.rendering.protocol import RenderRequest, RenderResponse


def validate(
    request: RenderRequest,
    response: RenderResponse,
    visible: bool,
) -> None:
    assert response.success
    assert response.request_id == request.request_id
    assert response.width == request.physical_width
    assert response.height == request.physical_height

    pixels = response.pixels

    assert len(pixels) == response.width * response.height * 4

    alpha = pixels[3::4]

    assert any(alpha) == visible

    for channel in range(3):
        assert all(
            value <= opacity
            for value, opacity in zip(
                pixels[channel::4], alpha, strict=True
            )
        ), "Invalid premultiplied alpha"


def compare(
    cpu: RenderResponse,
    gpu: RenderResponse,
) -> tuple[float, float]:
    first = cpu.pixels[3::4]
    second = gpu.pixels[3::4]

    common = 0
    union = 0
    difference = 0

    for a, b in zip(first, second, strict=True):
        common += int(a > 16 and b > 16)
        union += int(a > 16 or b > 16)
        difference += abs(a - b)

    iou = common / union if union else 1.0
    mae = difference / len(first)

    return iou, mae


def main() -> None:
    app = QGuiApplication([])
    cpu = CpuRenderer()
    gpu = GpuRenderer()

    line = ((100.0, 100.0), (700.0, 100.0))

    cases = [
        ("Empty", (), 1.0, False),
        ("Single point", ((100.0, 100.0),), 1.0, False),
        ("Repeated points", ((100.0, 100.0),) * 100, 1.0, False),
        ("Outside", ((-500.0, -500.0), (-100.0, -100.0)), 1.0, False),
        ("Clipped", ((-100.0, 200.0), (900.0, 200.0)), 1.0, True),
        ("Fractional", ((100.125, 100.75), (700.625, 300.25)), 1.0, True),
    ]

    for ratio in (1.0, 1.25, 1.5, 1.75, 2.0):
        cases.append((f"DPI {ratio:.2f}", line, ratio, True))

    cases.append((
        "Sharp turns",
        (
            (100.0, 100.0),
            (300.0, 100.0),
            (300.0, 250.0),
            (500.0, 250.0),
            (550.0, 100.0),
            (570.0, 250.0),
            (700.0, 250.0),
        ),
        1.0,
        True,
    ))

    try:
        for index, (name, points, ratio, visible) in enumerate(cases):
            request = RenderRequest(
                request_id=index + 1,
                width=800,
                height=450,
                pixel_ratio=ratio,
                points=points,
            )

            tick = perf_counter()
            first = cpu.render(request)
            cpu_ms = (perf_counter() - tick) * 1000

            tick = perf_counter()
            second = gpu.render(request)
            gpu_ms = (perf_counter() - tick) * 1000

            validate(request, first, visible)
            validate(request, second, visible)

            assert cpu.render(request).pixels == first.pixels
            assert gpu.render(request).pixels == second.pixels

            iou, mae = compare(first, second)

            print(
                f"{name:18} | "
                f"CPU: {cpu_ms:8.2f} ms | "
                f"GPU: {gpu_ms:8.2f} ms | "
                f"IoU: {iou:7.2%} | "
                f"MAE: {mae:8.5f} | PASS"
            )

        print("Premultiplied alpha: PASS")
        print("Repeated image consistency: PASS")
        print(f"Renderer compatibility: {len(cases)}/{len(cases)} PASS")

    finally:
        gpu.close()
        app.quit()


if __name__ == "__main__":
    main()
