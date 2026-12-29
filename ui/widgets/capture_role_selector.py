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
    from PySide6.QtWidgets import (
        QComboBox,
        QFileDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
    )

    from ui.icons import icon

    class CaptureRoleSelector(QFrame):
        remove_requested = Signal(object)

        def __init__(
            self,
            default_role: str = "receiver_primary",
            parent: Any = None,
            *,
            show_remove: bool = False,
        ) -> None:
            super().__init__(parent)
            self.setObjectName("panelCard")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(8)
            header = QHBoxLayout()
            header.setSpacing(8)
            role_label = QLabel("Role")
            role_label.setObjectName("helperText")
            self.role_combo = QComboBox()
            for value, label in ROLE_LABELS:
                self.role_combo.addItem(label, value)
            index = self.role_combo.findData(default_role)
            if index >= 0:
                self.role_combo.setCurrentIndex(index)
            self.host_edit = QLineEdit()
            self.host_edit.setPlaceholderText("Host (optional)")
            self.host_edit.setMaximumWidth(180)
            self.remove_button = QPushButton("Remove")
            self.remove_button.setProperty("variant", "danger")
            self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self))
            self.remove_button.setVisible(show_remove)
            header.addWidget(role_label)
            header.addWidget(self.role_combo)
            header.addStretch(1)
            header.addWidget(self.host_edit)
            header.addWidget(self.remove_button)
            layout.addLayout(header)

            row = QHBoxLayout()
            row.setSpacing(8)
            self.source_edit = QLineEdit()
            self.source_edit.setPlaceholderText("Capture file path")
            self.source_edit.setClearButtonEnabled(True)
            self.browse_button = QPushButton("Browse…")
            self.browse_button.setIcon(icon("folder"))
            self.browse_button.clicked.connect(self._browse)
            row.addWidget(self.source_edit, 1)
            row.addWidget(self.browse_button)
            layout.addLayout(row)

        def _browse(self) -> None:
            selected, _ = QFileDialog.getOpenFileName(
                self,
                "Choose a stream capture",
                "",
                "Stream captures (*.ts *.m2ts *.mts *.mp4 *.mkv *.webm *.flv *.aac *.mp3);;All files (*)",
            )
            if selected:
                self.source_edit.setText(selected)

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
