from src.core.scenario import Scenario, ScenarioAction
from src.core.scenario_layout import group_actions


def action(number: int, position: tuple[int, int] | None) -> ScenarioAction:
    return ScenarioAction(
        number=number,
        event_index=number - 1,
        time=0,
        label="A",
        position=position,
    )


def test_empty_groups() -> None:
    assert not group_actions(Scenario(duration=0))


def test_same_position() -> None:
    scenario = Scenario(
        duration=1,
        actions=[
            action(1, (100, 100)),
            action(2, (100, 100)),
        ],
    )

    groups = group_actions(scenario)

    assert len(groups) == 1
    assert len(groups[0].actions) == 2


def test_nearby_actions() -> None:
    scenario = Scenario(
        duration=1,
        actions=[
            action(1, (100, 100)),
            action(2, (110, 120)),
        ],
    )

    assert len(group_actions(scenario)) == 1


def test_distant_actions() -> None:
    scenario = Scenario(
        duration=1,
        actions=[
            action(1, (100, 100)),
            action(2, (500, 500)),
        ],
    )

    assert len(group_actions(scenario)) == 2


def test_keyboard_only() -> None:
    scenario = Scenario(
        duration=1,
        actions=[
            action(1, None),
            action(2, None),
        ],
    )

    groups = group_actions(scenario)

    assert len(groups) == 1
    assert groups[0].position is None


def test_preserve_action_order() -> None:
    scenario = Scenario(
        duration=1,
        actions=[
            action(1, (100, 100)),
            action(2, (500, 500)),
            action(3, (100, 100)),
        ],
    )

    groups = group_actions(scenario)

    assert len(groups) == 3
    assert [a.number for g in groups for a in g.actions] == [1, 2, 3]
