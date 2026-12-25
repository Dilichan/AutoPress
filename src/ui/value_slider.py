from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget


class ValueSlider(QWidget):
    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: float,
        suffix: str,
        scale: int = 1,
    ) -> None:
        super().__init__()

        self.scale = scale
        self.suffix = suffix

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(round(value * scale))

        self.label = QLabel()
        self.label.setMinimumWidth(65)
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.label)

        self.slider.valueChanged.connect(self.refresh)
        self.refresh()

    def value(self) -> float:
        return self.slider.value() / self.scale

    def refresh(self) -> None:
        value = self.value()

        if self.scale == 1:
            text = str(int(value))
        else:
            text = f"{value:.2f}".replace(".", ",")

        self.label.setText(f"{text}{self.suffix}")
