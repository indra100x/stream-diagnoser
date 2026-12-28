from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QCheckBox,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    class StreamInputWidget(QWidget):
        start_requested = Signal()
        stop_requested = Signal()

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            row = QHBoxLayout()
            self.source_edit = QLineEdit()
            self.source_edit.setPlaceholderText(
                "Saved capture path or stream URL (credentials are redacted before storage)"
            )
            self.browse_button = QPushButton("Browse capture…")
            self.browse_button.clicked.connect(self._browse)
            row.addWidget(QLabel("Source"))
            row.addWidget(self.source_edit, 1)
            row.addWidget(self.browse_button)
            layout.addLayout(row)

            controls = QHBoxLayout()
            self.allow_local_check = QCheckBox("Allow local/private network URL")
            self.allow_local_check.setToolTip(
                "Local network access is off by default. Saved file captures are always allowed."
            )
            self.media_check = QCheckBox("Include media probe/decode checks")
            self.media_check.setChecked(True)
            self.start_button = QPushButton("Start diagnosis")
            self.stop_button = QPushButton("Stop")
            self.stop_button.setEnabled(False)
            self.start_button.clicked.connect(self.start_requested.emit)
            self.stop_button.clicked.connect(self.stop_requested.emit)
            controls.addWidget(self.allow_local_check)
            controls.addWidget(self.media_check)
            controls.addStretch(1)
            controls.addWidget(self.start_button)
            controls.addWidget(self.stop_button)
            layout.addLayout(controls)

        def _browse(self) -> None:
            selected, _ = QFileDialog.getOpenFileName(
                self,
                "Choose a saved stream capture",
                "",
                "Stream captures (*.ts *.m2ts *.mts *.mp4 *.mkv *.webm *.flv *.aac *.mp3);;All files (*)",
            )
            if selected:
                self.source_edit.setText(selected)

        def source(self) -> str:
            return self.source_edit.text().strip()

        def set_source(self, source: str) -> None:
            self.source_edit.setText(source)

        def allow_local(self) -> bool:
            return self.allow_local_check.isChecked()

        def media_enabled(self) -> bool:
            return self.media_check.isChecked()

        def set_running(self, running: bool) -> None:
            self.start_button.setEnabled(not running)
            self.stop_button.setEnabled(running)
            self.source_edit.setEnabled(not running)
            self.browse_button.setEnabled(not running)
            self.allow_local_check.setEnabled(not running)
            self.media_check.setEnabled(not running)
else:

    class StreamInputWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
