from dataclasses import dataclass, field
from math import hypot

from src.core.scenario import Point, Scenario, ScenarioAction


@dataclass(slots=True)
class ActionGroup:
    number: int
    position: Point | None
    actions: list[ScenarioAction] = field(default_factory=list)


def group_actions(
    scenario: Scenario,
    radius: float = 40.0,
) -> list[ActionGroup]:
    if radius < 0:
        raise ValueError("Grouping radius cannot be negative")

    groups: list[ActionGroup] = []

    for action in scenario.actions:
        target: ActionGroup | None = None

        if groups:
            previous = groups[-1]

            if action.position is None:
                if previous.position is None:
                    target = previous

            elif previous.position is not None:
                distance = hypot(
                    action.position[0] - previous.position[0],
                    action.position[1] - previous.position[1],
                )

                if distance <= radius:
                    target = previous

        if target is None:
            target = ActionGroup(
                number=len(groups) + 1,
                position=action.position,
            )
            groups.append(target)

        target.actions.append(action)

    return groups
