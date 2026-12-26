import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from pytestqt.qtbot import QtBot

from src.core.scenario import Scenario, ScenarioAction
from src.ui.scenario_overlay import ScenarioOverlay
from tests.reference_progress import draw_reference_progress


def render_progress(
    overlay: ScenarioOverlay,
    reference: bool,
    ratio: float,
) -> QImage:
    image = QImage(
        round(overlay.width() * ratio),
        round(overlay.height() * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)

    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(overlay._font)

        if reference:
            draw_reference_progress(overlay, painter)
        else:
            overlay._draw_progress(painter)
    finally:
        painter.end()

    return image


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5, 1.75, 2.0])
@pytest.mark.parametrize("resize", [False, True])
def test_progress_pixel_equivalence(
    qtbot: QtBot,
    ratio: float,
    resize: bool,
) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)

    overlay.set_scenario(
        Scenario(
            duration=10,
            actions=[
                ScenarioAction(
                    i + 1,
                    i * 3,
                    i * 0.1,
                    "A" if i < 12 else "B",
                    (300, 300),
                )
                for i in range(24)
            ],
        )
    )

    overlay._ensure_cache()

    assert len(overlay._rows) == 2

    for index in (-1, 0, 1, 3, 15, 33, 36, 69, 100, 15, -1):
        overlay.set_progress(index)

        if resize and index == 36:
            overlay.resize(1000, 700)
            overlay._ensure_cache()

        expected = render_progress(overlay, True, ratio)
        actual = render_progress(overlay, False, ratio)

        assert actual == expected, f"Pixel mismatch at index {index}"
