import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from src.core.events import Macro, MouseMoveEvent
from src.core.hardware_metrics import HardwareMetric, HardwareReading
from src.core.monitor_geometry import MonitorGeometry
from src.core.scenario import Scenario, ScenarioAction
from src.storage.macros import MacroStorage
from src.storage.settings import OverlaySettings
from src.ui.macro_library import MacroLibrary
from src.ui.overlay import Overlay
from src.ui.scenario_overlay import ScenarioOverlay
from src.ui.tray import make_icon

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "images"


def to_image(pixmap: QPixmap) -> Image.Image:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)

    if not pixmap.save(buffer, "PNG"):
        raise RuntimeError("Cannot render PNG")

    return Image.open(BytesIO(buffer.data().data())).convert("RGBA")


def capture(widget: QWidget) -> Image.Image:
    widget.show()
    QApplication.processEvents()
    return to_image(widget.grab())


def background(image: Image.Image, padding: int = 24) -> Image.Image:
    canvas = Image.new(
        "RGBA",
        (image.width + padding * 2, image.height + padding * 2),
        "#0f172a",
    )
    canvas.alpha_composite(image, (padding, padding))
    return canvas.convert("RGB")


def generate_logo() -> None:
    image = to_image(make_icon("#94a3b8").pixmap(64, 64))
    image.resize((256, 256), Image.Resampling.LANCZOS).save(OUTPUT / "logo.png")


def generate_overlay() -> None:
    widget = Overlay(OverlaySettings(opacity=1.0, hints_visible=True, visible=False))
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    widget.set_fps("144 FPS")
    readings = {
        HardwareMetric.CPU_LOAD: (HardwareReading(None, 24.6),),
        HardwareMetric.GPU_TEMPERATURE: (HardwareReading(None, 68.2),),
        HardwareMetric.MEMORY_LOAD: (HardwareReading(None, 38.1),),
    }
    widget.set_hardware_metrics(list(readings), readings)
    widget.settings.visible = True
    widget.refresh()
    background(capture(widget)).save(OUTPUT / "overlay.png")
    widget.close()


def generate_library() -> None:
    with TemporaryDirectory() as directory:
        storage = MacroStorage(Path(directory))
        selected_id = None

        for name, duration in (
            ("Работа с документами", 12.4),
            ("Заполнение формы", 8.2),
            ("Обработка таблицы", 24.6),
            ("Повторяющиеся действия", 5.8),
        ):
            macro = Macro(
                duration=duration,
                events=[
                    MouseMoveEvent(
                        time=duration * i / 100,
                        x=100 + i,
                        y=200 + i,
                    )
                    for i in range(100)
                ],
            )
            path = storage.save(macro)
            storage.rename(path, name)
            selected_id = macro.id

        widget = MacroLibrary(storage, selected_id)
        widget.resize(440, 420)
        background(capture(widget)).save(OUTPUT / "library.png")
        widget.close()


def generate_scenario() -> None:
    widget = ScenarioOverlay()
    widget.resize(960, 540)

    widget.set_monitor(
        MonitorGeometry(
            name="Demo",
            x=0,
            y=0,
            width=960,
            height=540,
            scale=1.0,
            primary=True,
        )
    )

    trajectory = [
        (90, 110),
        (150, 145),
        (230, 145),
        (310, 200),
        (390, 200),
        (480, 290),
        (570, 290),
        (660, 350),
        (780, 350),
        (850, 430),
    ]

    actions = [
        ScenarioAction(1, 0, 0.5, "ЛКМ", (150, 145)),
        ScenarioAction(2, 1, 1.0, "Ctrl + A", (150, 145)),
        ScenarioAction(3, 2, 1.5, "Ctrl + C", (150, 145)),
        ScenarioAction(4, 3, 2.0, "ЛКМ", (390, 200)),
        ScenarioAction(5, 4, 2.5, "Ctrl + V", (390, 200)),
        ScenarioAction(6, 5, 3.0, "Scroll Down (120)", (570, 290)),
        ScenarioAction(7, 6, 3.5, "ЛКМ", (780, 350)),
        ScenarioAction(8, 7, 4.0, "Enter", (780, 350)),
    ]

    widget.set_scenario(
        Scenario(
            duration=4.5,
            trajectory=trajectory,
            actions=actions,
        )
    )

    frames: list[Image.Image] = []

    for index in range(-1, len(actions)):
        widget.set_progress(index)
        frame = background(capture(widget), padding=12)
        frames.append(frame)

    frames[4].save(OUTPUT / "scenario.png")

    frames[0].save(
        OUTPUT / "demo.gif",
        save_all=True,
        append_images=frames[1:],
        duration=[1000] + [450] * 7 + [1800],
        loop=0,
        optimize=True,
    )

    widget.close()


def main() -> None:
    os.environ["QT_QPA_PLATFORM"] = "windows"
    os.environ["QT_SCALE_FACTOR"] = "1"

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    OUTPUT.mkdir(parents=True, exist_ok=True)

    generate_logo()
    generate_overlay()
    generate_library()
    generate_scenario()

    for path in sorted(OUTPUT.iterdir()):
        if path.is_file():
            print(f"{path.name}: {path.stat().st_size / 1024:.1f} KB")

    app.quit()


if __name__ == "__main__":
    main()


