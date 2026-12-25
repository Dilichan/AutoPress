from src.core.scenario import ScenarioAction
from src.core.scenario_runs import compress_actions


def action(number: int, label: str) -> ScenarioAction:
    return ScenarioAction(number, number - 1, 0, label, None)


def test_empty() -> None:
    assert not compress_actions([])


def test_repeated_key() -> None:
    runs = compress_actions(
        [
            action(1, "E"),
            action(2, "E"),
            action(3, "E"),
        ]
    )

    assert len(runs) == 1
    assert runs[0].count == 3
    assert runs[0].display_label() == "01  E ×3"


def test_nonconsecutive_keys() -> None:
    runs = compress_actions(
        [
            action(1, "E"),
            action(2, "A"),
            action(3, "E"),
        ]
    )

    assert len(runs) == 3


def test_partial_progress() -> None:
    run = compress_actions(
        [
            action(1, "E"),
            action(2, "E"),
            action(3, "E"),
        ]
    )[0]

    assert run.display_label(1) == "01  E ×2/3"
    assert not run.is_completed(1)
    assert run.is_completed(2)
    assert run.display_label(2) == "01  E ×3"


def test_single_action() -> None:
    run = compress_actions([action(1, "Ctrl + A")])[0]

    assert run.display_label() == "01  Ctrl + A"


def test_repeated_mouse_clicks() -> None:
    runs = compress_actions(
        [
            action(1, "ЛКМ"),
            action(2, "ЛКМ"),
        ]
    )

    assert runs[0].count == 2
