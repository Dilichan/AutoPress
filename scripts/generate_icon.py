from io import BytesIO
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

from src.ui.tray import make_icon


def main() -> None:
    app = QApplication([])
    icon = make_icon("#94a3b8")
    pixmap = icon.pixmap(64, 64)

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")

    image = Image.open(BytesIO(bytes(buffer.data()))).convert("RGBA")
    image = image.resize((256, 256), Image.Resampling.LANCZOS)

    target = Path("assets/autopress.ico")
    target.parent.mkdir(parents=True, exist_ok=True)

    image.save(
        target,
        format="ICO",
        sizes=[
            (16, 16),
            (24, 24),
            (32, 32),
            (48, 48),
            (64, 64),
            (128, 128),
            (256, 256),
        ],
    )

    print(f"Icon created: {target.resolve()}")
    app.quit()


if __name__ == "__main__":
    main()
