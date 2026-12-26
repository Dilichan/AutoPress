from pathlib import Path
from random import Random
from time import perf_counter

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)


def main() -> None:
    app = QGuiApplication([])
    width, height = 2560, 1440

    Path("build").mkdir(exist_ok=True)

    rng = Random(42)

    for count in (0,):
        points = [
            (
                rng.randrange(width),
                rng.randrange(height),
            )
            for _ in range(count)
        ]

        if count == 0:
            points = [
                (100, 100),
                (300, 100),
                (300, 250),
                (500, 250),
                (550, 100),
                (570, 250),
                (800, 250),
                (900, 100),
                (1100, 100),
                (1100, 100),
                (900, 100),
                (900, 400),
                (904, 400),
                (904, 404),
                (908, 404),
                (912, 400),
                (916, 404),
                (920, 400),
                (1200, 400),
                (1400, 600),
                (1200, 800),
                (1200, 800),
                (1400, 800),
                (1200, 800),
                (1600, 800),
                (1600, 804),
                (1604, 804),
            ]

        if count not in (0, 1000):
            continue

        image = QImage(
            width,
            height,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(Qt.GlobalColor.transparent)

        pen = QPen(QColor("#60a5fa"), 2)
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setCapStyle(Qt.PenCapStyle.SquareCap)
        pen.setJoinStyle(Qt.PenJoinStyle.BevelJoin)

        tick = perf_counter()

        path = QPainterPath()

        if points:
            path.moveTo(*points[0])

            for point in points[1:]:
                path.lineTo(*point)

        painter = QPainter(image)

        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        finally:
            painter.end()

        elapsed = (perf_counter() - tick) * 1000

        name = "geometry" if count == 0 else "trajectory"
        output = f"build/cpu_joins_{name}.png"

        if not image.save(output):
            raise RuntimeError("Image save failed")

        print(f"{name}: {len(points)} points | {elapsed:.2f} ms | {output}")

    app.quit()


if __name__ == "__main__":
    main()
