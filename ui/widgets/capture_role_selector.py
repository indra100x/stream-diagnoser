from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

ROLE_LABELS = (
    ("receiver_primary", "Receiver capture"),
    ("source_reference", "Source/reference capture"),
    ("receiver_secondary", "Second receiver/path"),
    ("local_file_reference", "Local file reference"),
)

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

    class CaptureRoleSelector(QWidget):
        remove_requested = Signal(object)

        def __init__(self, default_role: str = "receiver_primary", parent: Any = None) -> None:
            super().__init__(parent)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            self.role_combo = QComboBox()
            for value, label in ROLE_LABELS:
                self.role_combo.addItem(label, value)
            index = self.role_combo.findData(default_role)
            if index >= 0:
                self.role_combo.setCurrentIndex(index)
            self.source_edit = QLineEdit()
            self.source_edit.setPlaceholderText("Capture file path")
            self.host_edit = QLineEdit()
            self.host_edit.setPlaceholderText("Host label (optional)")
            self.remove_button = QPushButton("Remove")
            self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self))
            layout.addWidget(QLabel("Role"))
            layout.addWidget(self.role_combo)
            layout.addWidget(QLabel("Capture"))
            layout.addWidget(self.source_edit, 1)
            layout.addWidget(self.host_edit)
            layout.addWidget(self.remove_button)

        def role(self) -> str:
            return str(self.role_combo.currentData())

        def source(self) -> str:
            return self.source_edit.text().strip()

        def host_label(self) -> str:
            return self.host_edit.text().strip()

        def set_role(self, role: str) -> None:
            index = self.role_combo.findData(role)
            if index >= 0:
                self.role_combo.setCurrentIndex(index)
else:

    class CaptureRoleSelector:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
