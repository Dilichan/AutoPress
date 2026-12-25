from src.core.scenario_geometry import Rect, place_label


def test_intersection() -> None:
    assert Rect(0, 0, 100, 100).intersects(Rect(50, 50, 100, 100))


def test_separate_rectangles() -> None:
    assert not Rect(0, 0, 100, 100).intersects(Rect(200, 200, 100, 100))


def test_spacing() -> None:
    first = Rect(0, 0, 100, 100)
    second = Rect(105, 0, 100, 100)

    assert not first.intersects(second)
    assert first.intersects(second, gap=12)


def test_normal_placement() -> None:
    bounds = Rect(0, 0, 1920, 1080)

    result = place_label((500, 500), 200, 100, bounds, [])

    assert result is not None
    assert bounds.contains(result)


def test_screen_edges() -> None:
    bounds = Rect(0, 0, 1920, 1080)

    for anchor in [(0, 0), (1919, 1079), (0, 1079), (1919, 0)]:
        result = place_label(anchor, 200, 100, bounds, [])

        assert result is not None
        assert bounds.contains(result)


def test_multiple_labels() -> None:
    bounds = Rect(0, 0, 1920, 1080)
    occupied: list[Rect] = []

    for _ in range(10):
        result = place_label((500, 500), 200, 100, bounds, occupied)

        assert result is not None
        assert not any(result.intersects(other, gap=12) for other in occupied)

        occupied.append(result)


def test_negative_monitor_coordinates() -> None:
    bounds = Rect(-1920, 0, 1920, 1080)

    result = place_label((-1500, 500), 200, 100, bounds, [])

    assert result is not None
    assert bounds.contains(result)


def test_oversized_label() -> None:
    bounds = Rect(0, 0, 100, 100)

    assert place_label((50, 50), 200, 200, bounds, []) is None


def test_no_available_space() -> None:
    bounds = Rect(0, 0, 100, 100)

    assert place_label((50, 50), 50, 50, bounds, [bounds]) is None


def test_trajectory_intersection() -> None:
    from src.core.scenario_geometry import intersects_trajectory

    rect = Rect(100, 100, 100, 100)

    assert intersects_trajectory(rect, [(0, 150), (300, 150)])
    assert not intersects_trajectory(rect, [(0, 50), (300, 50)])


def test_trajectory_padding() -> None:
    from src.core.scenario_geometry import intersects_trajectory

    rect = Rect(100, 100, 100, 100)

    assert intersects_trajectory(rect, [(0, 96), (300, 96)])


def test_avoid_trajectory() -> None:
    from src.core.scenario_geometry import (
        intersects_trajectory,
        place_label_avoiding_trajectory,
    )

    bounds = Rect(0, 0, 800, 600)
    trajectory = [(0, 0), (600, 600)]

    result = place_label_avoiding_trajectory((200, 200), 150, 100, bounds, [], trajectory)

    assert result is not None
    assert bounds.contains(result)
    assert not intersects_trajectory(result, trajectory)


def test_trajectory_fallback() -> None:
    from src.core.scenario_geometry import place_label_avoiding_trajectory

    bounds = Rect(0, 0, 100, 100)

    result = place_label_avoiding_trajectory((50, 50), 100, 100, bounds, [], [(0, 0), (100, 100)])

    assert result == bounds
