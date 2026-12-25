from time import perf_counter

from PySide6.QtWidgets import QApplication

from src.core.scenario import Scenario, ScenarioAction
from src.ui.scenario_overlay import ScenarioOverlay


def main() -> None:
    app = QApplication([])
    overlay = ScenarioOverlay()
    overlay.resize(2560, 1440)

    trajectory = [
        (100 + i % 2200, 100 + (i * 3) % 1200)
        for i in range(10000)
    ]

    actions = [
        ScenarioAction(
            i + 1,
            i,
            i * 0.1,
            "ABCDE"[i % 5],
            (
                100 + (i // 5 % 10) * 220,
                100 + (i // 50) * 120,
            ),
        )
        for i in range(500)
    ]

    scenario = Scenario(
        duration=60,
        trajectory=trajectory,
        actions=actions,
    )

    started = perf_counter()
    overlay.set_scenario(scenario)
    grouping = perf_counter() - started

    started = perf_counter()
    overlay._ensure_cache()
    rendering = perf_counter() - started

    overlay.show()
    app.processEvents()

    started = perf_counter()

    for i in range(100):
        overlay.set_progress(i * 5)
        overlay.repaint()
        app.processEvents()

    elapsed = perf_counter() - started

    print(f"Trajectory points: {len(trajectory)}")
    print(f"Actions: {len(actions)}")
    print(f"Groups: {len(overlay._groups)}")
    print(f"Visible rows: {len(overlay._rows)}")
    print(f"Grouping: {grouping * 1000:.2f} ms")
    print(f"Initial rendering: {rendering * 1000:.2f} ms")
    print(f"Average progress update: {elapsed * 10:.2f} ms")
    print(f"Progress updates per second: {100 / elapsed:.2f}")

    overlay.close()


if __name__ == "__main__":
    main()
