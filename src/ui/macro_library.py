from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from src.storage.macros import MacroStorage


class MacroLibrary(QDialog):
    def __init__(
        self,
        storage: MacroStorage,
        selected_id: str | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.storage = storage
        self.selected_id = selected_id

        self.setWindowTitle("Библиотека макросов")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.resize(440, 340)

        self.setStyleSheet("""
            QDialog {
                background: #171b22;
                color: #e5e7eb;
            }
            QLabel {
                color: #e5e7eb;
                font-size: 13px;
            }
            QListWidget {
                background: #202630;
                color: #e5e7eb;
                border: 1px solid #343b46;
                border-radius: 6px;
                padding: 5px;
                outline: none;
            }
            QListWidget::item {
                padding: 10px;
            }
            QListWidget::item:selected {
                background: #344c70;
                border-radius: 4px;
            }
        """)

        self.heading = QLabel("Библиотека макросов")
        self.entries = QListWidget()
        self.hints = QLabel(
            "Стрелки: выбор | Enter: подтвердить\n"
            "F2: переименовать | Delete: удалить\n"
            "Esc: закрыть"
        )

        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.entries)
        layout.addWidget(self.hints)

        self.rename_editor = QLineEdit()
        self.rename_editor.hide()
        layout.insertWidget(2, self.rename_editor)

        self._rename_path: Path | None = None

        self.rename_editor.returnPressed.connect(
            self.finish_rename
        )

        self._shortcuts = []

        for key, callback in (
            ("Return", self.choose),
            ("Enter", self.choose),
            ("F2", self.rename_current),
            ("Delete", self.delete_current),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

        self.entries.itemDoubleClicked.connect(
            lambda _: self.choose()
        )

        self.reload()
        self.entries.setFocus()

    def reload(self) -> None:
        self.entries.clear()
        selected_row = 0
        invalid = 0

        for path in self.storage.list_macros():
            try:
                macro = self.storage.load(path)
            except (OSError, ValueError):
                invalid += 1
                continue

            item = QListWidgetItem(
                f"{path.stem}\n"
                f"{macro.duration:.2f} сек. | "
                f"{len(macro.events)} событий"
            )

            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.entries.addItem(item)

            if macro.id == self.selected_id:
                selected_row = self.entries.count() - 1

        self.heading.setText(
            f"Библиотека макросов: {self.entries.count()}"
            f" | Ошибок: {invalid}"
        )

        if self.entries.count():
            self.entries.setCurrentRow(selected_row)

    def current_path(self) -> Path | None:
        item = self.entries.currentItem()

        if item is None:
            return None

        return Path(item.data(Qt.ItemDataRole.UserRole))

    def choose(self) -> None:
        if self._rename_path is not None:
            self.finish_rename()
            return

        path = self.current_path()

        if path is None:
            return

        try:
            self.selected_id = self.storage.load(path).id
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Ошибка", str(error))
            self.reload()
            return

        self.accept()

    def rename_current(self) -> None:
        if self._rename_path is not None:
            return

        path = self.current_path()

        if path is None:
            return

        self._rename_path = path
        self.entries.setEnabled(False)
        self.rename_editor.setText(path.stem)
        self.rename_editor.show()
        self.rename_editor.setFocus()
        self.rename_editor.selectAll()

        self.hints.setText(
            "Enter: сохранить имя | Esc: отменить"
        )

        for shortcut in self._shortcuts:
            shortcut.setEnabled(False)

    def finish_rename(self) -> None:
        path = self._rename_path

        if path is None:
            return

        try:
            self.storage.rename(
                path, self.rename_editor.text()
            )
        except (OSError, ValueError) as error:
            self.hints.setText(f"Ошибка: {error}")
            self.rename_editor.setFocus()
            return

        self.cancel_rename()
        self.reload()

    def cancel_rename(self) -> None:
        self._rename_path = None
        self.rename_editor.hide()
        self.entries.setEnabled(True)
        self.entries.setFocus()

        for shortcut in self._shortcuts:
            shortcut.setEnabled(True)

        self.hints.setText(
            "Стрелки: выбор | Enter: подтвердить\n"
            "F2: переименовать | Delete: удалить\n"
            "Esc: закрыть"
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            self._rename_path is not None
            and event.key() == Qt.Key.Key_Escape
        ):
            self.cancel_rename()
            event.accept()
            return

        super().keyPressEvent(event)


    def delete_current(self) -> None:
        path = self.current_path()

        if path is None:
            return

        answer = QMessageBox.question(
            self,
            "Удаление макроса",
            f"Удалить запись?\n{path.stem}",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            macro = self.storage.load(path)
            self.storage.delete(path)

            if macro.id == self.selected_id:
                self.selected_id = None

        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Ошибка", str(error))

        self.reload()


