from collections.abc import Iterator

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QPixmap
from pytestqt.qtbot import QtBot

from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario, ScenarioAction
from src.core.scenario_geometry import TrajectoryIndex
from src.rendering.dispatcher import RenderCompletion
from src.rendering.manager import RenderManager, RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.ui.scenario_overlay import ScenarioOverlay


@pytest.fixture
def dispatcher() -> Iterator[MultiRenderDispatcher]:
    instance = MultiRenderDispatcher(RenderManager(mode=RenderMode.CPU))

    try:
        yield instance
    finally:
        assert instance.close(10)


def create_overlay(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
    origin: int = 0,
) -> ScenarioOverlay:
    overlay = ScenarioOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)

    overlay.set_monitor(MonitorGeometry("Test", origin, 0, 800, 600, primary=origin == 0))

    overlay.attach_dispatcher(dispatcher)
    return overlay


def make_scenario(origin: int = 0) -> Scenario:
    return Scenario(
        duration=1,
        trajectory=[
            (origin + 100, 100),
            (origin + 500, 100),
            (origin + 500, 400),
        ],
    )


def wait_render(qtbot: QtBot, overlay: ScenarioOverlay) -> None:
    qtbot.waitUntil(
        lambda: overlay._trajectory_background is not None,
        timeout=5000,
    )


def has_visible_pixels(pixmap: QPixmap, area: QRect) -> bool:
    image = pixmap.toImage()
    ratio = pixmap.devicePixelRatio()
    return any(
        image.pixelColor(x, y).alpha() > 0
        for x in range(round(area.left() * ratio), round((area.right() + 1) * ratio))
        for y in range(round(area.top() * ratio), round((area.bottom() + 1) * ratio))
    )


def test_first_scenario_frame_shows_actions_and_trajectory_together(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    scenario = make_scenario()
    scenario.actions.append(ScenarioAction(1, 0, 0.5, "Enter", (360, 300)))
    overlay.set_scenario(scenario)
    overlay._ensure_cache()
    overlay._render_timer.stop()
    action_area = overlay._row_regions[0]
    trajectory_area = QRect(230, 99, 20, 3)

    overlay.set_progress(0)
    pending = overlay.grab()
    assert not has_visible_pixels(pending, action_area)
    assert not has_visible_pixels(pending, trajectory_area)

    overlay._render_timer.start()
    wait_render(qtbot, overlay)
    visible = overlay.grab()
    assert has_visible_pixels(visible, action_area)
    assert has_visible_pixels(visible, trajectory_area)
    assert overlay._row_states == [1]


def test_failed_trajectory_render_falls_back_to_local_painter(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()
    generation = overlay._render_generation
    assert generation is not None
    completion = RenderCompletion(generation=generation, error="test render failure")
    monkeypatch.setattr(dispatcher, "poll", lambda _channel: completion)

    overlay._poll_trajectory()

    assert overlay._render_generation is None
    assert has_visible_pixels(overlay.grab(), QRect(230, 99, 20, 3))


def test_async_image_delivery(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)

    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()

    assert overlay._background is not None
    assert overlay._trajectory_background is None
    assert overlay._render_timer.isActive()

    wait_render(qtbot, overlay)

    pixmap = overlay._trajectory_background
    assert pixmap is not None
    assert not pixmap.isNull()
    assert not overlay._render_timer.isActive()

    ratio = overlay.devicePixelRatioF()

    assert pixmap.width() == round(800 * ratio)
    assert pixmap.height() == round(600 * ratio)
    assert pixmap.devicePixelRatio() == ratio


def test_image_transparency(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()

    wait_render(qtbot, overlay)

    pixmap = overlay._trajectory_background
    assert pixmap is not None

    image = pixmap.toImage()
    ratio = pixmap.devicePixelRatio()

    assert image.pixelColor(0, 0).alpha() == 0

    assert any(
        image.pixelColor(
            round(x * ratio),
            round(100 * ratio),
        ).alpha()
        > 0
        for x in range(100, 150)
    )


def test_progress_preserves_both_caches(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()

    wait_render(qtbot, overlay)

    trajectory = overlay._trajectory_background
    background = overlay._background

    for index in range(100):
        overlay.set_progress(index)
        overlay._ensure_cache()

    assert overlay._trajectory_background is trajectory
    assert overlay._background is background
    assert not overlay._render_timer.isActive()


def test_scenario_replacement(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()

    previous = overlay._render_generation

    overlay.set_scenario(
        Scenario(
            duration=1,
            trajectory=[(100, 300), (500, 300)],
        )
    )

    assert overlay._trajectory_background is None

    overlay._ensure_cache()

    assert overlay._render_generation != previous

    wait_render(qtbot, overlay)

    pixmap = overlay._trajectory_background
    assert pixmap is not None

    image = pixmap.toImage()
    ratio = pixmap.devicePixelRatio()

    assert (
        image.pixelColor(
            round(120 * ratio),
            round(100 * ratio),
        ).alpha()
        == 0
    )

    assert any(
        image.pixelColor(
            round(x * ratio),
            round(300 * ratio),
        ).alpha()
        > 0
        for x in range(100, 150)
    )


def test_resize_replaces_image(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()

    wait_render(qtbot, overlay)

    previous = overlay._trajectory_background

    overlay.resize(1000, 700)
    overlay._ensure_cache()

    wait_render(qtbot, overlay)

    current = overlay._trajectory_background
    assert current is not None
    assert current is not previous
    assert current.width() == round(1000 * overlay.devicePixelRatioF())


def test_two_independent_overlays(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    first = create_overlay(qtbot, dispatcher)
    second = create_overlay(qtbot, dispatcher, -800)

    first.set_scenario(make_scenario())
    second.set_scenario(make_scenario(-800))

    first._ensure_cache()
    second._ensure_cache()

    assert first._render_channel != second._render_channel

    wait_render(qtbot, first)
    wait_render(qtbot, second)

    assert first._trajectory_background is not None
    assert second._trajectory_background is not None

    first.detach_dispatcher()

    assert first._render_channel is None
    assert second._render_channel is not None
    assert second._trajectory_background is not None


def test_detach_invalidates_request(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(make_scenario())
    overlay._ensure_cache()

    channel = overlay._render_channel
    assert channel is not None

    overlay.detach_dispatcher()

    assert overlay._dispatcher is None
    assert overlay._render_channel is None
    assert overlay._render_generation is None
    assert overlay._trajectory_background is None
    assert not overlay._render_timer.isActive()

    qtbot.waitUntil(
        lambda: not dispatcher.busy(channel),
        timeout=5000,
    )

    assert dispatcher.poll(channel) is None

    overlay._ensure_cache()
    assert overlay._trajectory_background is not None


def test_empty_trajectory(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
) -> None:
    overlay = create_overlay(qtbot, dispatcher)
    overlay.set_scenario(Scenario(duration=0))
    overlay._ensure_cache()

    wait_render(qtbot, overlay)

    pixmap = overlay._trajectory_background
    assert pixmap is not None

    image = pixmap.toImage()

    for x in range(0, image.width(), 50):
        for y in range(0, image.height(), 50):
            assert image.pixelColor(x, y).alpha() == 0


@pytest.mark.parametrize("submission_fails", [False, True])
def test_cache_build_uses_current_trajectory_coordinates(
    qtbot: QtBot,
    dispatcher: MultiRenderDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    submission_fails: bool,
) -> None:
    class ObservedOverlay(ScenarioOverlay):
        conversions = 0
        indexed: list[tuple[int, int]]

        def _iter_local_trajectory(self) -> Iterator[tuple[float, float]]:
            self.conversions += 1
            yield from super()._iter_local_trajectory()

        def _build_trajectory_index(
            self, trajectory: list[tuple[int, int]]
        ) -> TrajectoryIndex:
            self.indexed = trajectory
            return super()._build_trajectory_index(trajectory)

    overlay = ObservedOverlay()
    qtbot.addWidget(overlay)
    overlay.resize(800, 600)
    overlay.attach_dispatcher(dispatcher)

    if submission_fails:
        def reject_submission(*args: object) -> int:
            raise RuntimeError("Worker unavailable")

        monkeypatch.setattr(dispatcher, "submit", reject_submission)

    def check_cache(points: list[tuple[int, int]]) -> None:
        before = overlay.conversions
        expected = [overlay.local_point(point) for point in points]

        overlay._ensure_cache()

        assert overlay.indexed == [(round(p.x()), round(p.y())) for p in expected]
        assert overlay.conversions == before + (2 if submission_fails else 1)

    points = [(-303, -103), (-4, -2), (2, 4), (103, 103)]
    scenario = Scenario(duration=1, trajectory=points.copy())
    overlay.set_scenario(scenario)
    check_cache(points)

    overlay.move(-301, -101)
    check_cache(points)

    for index, scale in enumerate((2.0, 1.25)):
        overlay.set_monitor(MonitorGeometry(str(index), -300, -100, 800, 600, scale))
        check_cache(points)

    overlay.set_scenario(Scenario(duration=0))
    check_cache([])
    assert scenario.trajectory == points
