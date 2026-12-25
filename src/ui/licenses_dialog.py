from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class LicensesDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()

        self.setWindowTitle("AutoPress | Лицензии")
        self.resize(850, 650)

        root = Path(__file__).resolve().parents[2]
        directory = root / "licenses"

        self.documents = [
            root / "LICENSE",
            root / "THIRD_PARTY_NOTICES.md",
        ]
        self.documents.extend(sorted(path for path in directory.rglob("*") if path.is_file()))
        self.documents = [path for path in self.documents if path.is_file()]

        layout = QVBoxLayout(self)

        self.selector = QComboBox()
        for path in self.documents:
            self.selector.addItem(path.relative_to(root).as_posix())

        layout.addWidget(self.selector)

        self.viewer = QPlainTextEdit()
        self.viewer.setReadOnly(True)
        layout.addWidget(self.viewer)

        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

        self.selector.currentIndexChanged.connect(self.load_document)
        self.load_document(self.selector.currentIndex())

    def load_document(self, index: int) -> None:
        if not 0 <= index < len(self.documents):
            self.viewer.setPlainText("Лицензионные документы не найдены.")
            return

        try:
            content = self.documents[index].read_text(
                encoding="utf-8",
                errors="replace",
            )
        except OSError as error:
            content = f"Не удалось открыть документ: {error}"

        self.viewer.setPlainText(content)
