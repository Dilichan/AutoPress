import pytest

from src.core.scenario import ScenarioAction
from src.core.scenario_runs import compress_actions


def test_compression_rejects_unordered_actions() -> None:
    actions = [
        ScenarioAction(1, 10, 0.01, "A", None),
        ScenarioAction(2, 5, 0.02, "A", None),
    ]

    with pytest.raises(ValueError, match="ordered"):
        compress_actions(actions)


def test_compression_accepts_equal_indices() -> None:
    actions = [
        ScenarioAction(1, 5, 0.01, "A", None),
        ScenarioAction(2, 5, 0.01, "A", None),
    ]

    runs = compress_actions(actions)

    assert len(runs) == 1
    assert runs[0].completed_count(5) == 2
