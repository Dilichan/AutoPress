import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QRegion
from pytestqt.qtbot import QtBot

from src.core.scenario import Scenario, ScenarioAction
from src.ui.scenario_overlay import ScenarioOverlay
from tests.reference_progress import draw_reference_progress


def compose(
    overlay: ScenarioOverlay,
    image: QImage,
    region: QRegion | None = None,
) -> None:
    painter = QPainter(image)

    try:
        if region is not None:
            painter.setClipRegion(region)

        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Source
        )
        painter.fillRect(overlay.rect(), Qt.GlobalColor.transparent)

        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_SourceOver
        )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(overlay._font)

        if overlay._trajectory_background is not None:
            painter.drawPixmap(0, 0, overlay._trajectory_background)

        if overlay._background is not None:
            painter.drawPixmap(0, 0, overlay._background)

        if region is None:
            draw_reference_progress(overlay, painter)
        else:
            overlay._paint_region = region

            try:
                overlay._draw_progress(painter)
            finally:
                overlay._paint_region = None
    finally:
        painter.end()


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5, 1.75, 2.0])
@pytest.mark.parametrize("pattern", ["forward", "reverse", "jumps", "reset"])
def test_incremental_composition(
    qtbot: QtBot,
    ratio: float,
    pattern: str,
) -> None:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)

    overlay.set_scenario(
        Scenario(
            duration=10,
            trajectory=[(100, 100), (700, 500)],
            actions=[
                ScenarioAction(
                    i + 1,
                    i * 3,
                    i * 0.1,
                    chr(65 + i // 8),
                    (200 + (i // 8) * 150, 250),
                )
                for i in range(24)
            ],
        )
    )

    overlay._ensure_cache()
    assert len(overlay._rows) == 3

    def make_image() -> QImage:
        image = QImage(
            round(overlay.width() * ratio),
            round(overlay.height() * ratio),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        return image

    actual = make_image()
    compose(overlay, actual)

    sequences = {
        "forward": list(range(-1, 75)),
        "reverse": list(range(75, -2, -1)),
        "jumps": [-1, 30, 70, 5, 60, 15, 100, -1],
        "reset": [-1, 100, -1, 100, -1, 100, -1],
    }

    for index in sequences[pattern]:
        previous = overlay._row_states.copy()
        overlay.set_progress(index)

        region = QRegion()

        for row, state in enumerate(overlay._row_states):
            if state != previous[row]:
                region = region.united(
                    QRegion(overlay._row_regions[row])
                )

        if not region.isEmpty():
            compose(overlay, actual, region)

        expected = make_image()
        compose(overlay, expected)

        assert actual == expected, (
            f"Composition mismatch: {pattern}, "
            f"DPI={ratio}, index={index}"
        )
