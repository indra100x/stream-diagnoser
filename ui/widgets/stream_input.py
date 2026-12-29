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
        QSpinBox,
        QVBoxLayout,
        QWidget,
    )

    from ui.icons import icon

    class StreamInputWidget(QWidget):
        start_requested = Signal()
        stop_requested = Signal()

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)
            source_label = QLabel("Capture file or stream URL")
            source_label.setObjectName("helperText")
            layout.addWidget(source_label)
            row = QHBoxLayout()
            row.setSpacing(8)
            self.source_edit = QLineEdit()
            self.source_edit.setObjectName("sourceEdit")
            self.source_edit.setClearButtonEnabled(True)
            self.source_edit.setPlaceholderText(
                "Paste an authorized stream URL or choose a saved capture file…"
            )
            self.source_edit.setToolTip(
                "Credentials in URLs are redacted before anything is displayed or stored."
            )
            self.live_limit_label = QLabel("Live limit")
            self.live_limit_label.setObjectName("helperText")
            self.live_capture_spin = QSpinBox()
            self.live_capture_spin.setRange(1, 300)
            self.live_capture_spin.setValue(10)
            self.live_capture_spin.setSuffix(" s")
            self.live_capture_spin.setFixedWidth(76)
            self.live_capture_spin.setToolTip(
                "Maximum seconds captured from a live stream URL before analysis. "
                "Stopping early analyzes the portion already received."
            )
            self.live_capture_spin.setAccessibleName("Live capture limit in seconds")
            self.browse_button = QPushButton("Browse file…")
            self.browse_button.setIcon(icon("folder"))
            self.browse_button.clicked.connect(self._browse)
            row.addWidget(self.source_edit, 1)
            row.addWidget(self.live_limit_label)
            row.addWidget(self.live_capture_spin)
            row.addWidget(self.browse_button)
            layout.addLayout(row)

            controls = QHBoxLayout()
            controls.setSpacing(16)
            self.media_check = QCheckBox("Include media probe / decode checks")
            self.media_check.setChecked(True)
            self.media_check.setToolTip(
                "Runs FFprobe and decoder checks in addition to transport and timing diagnostics."
            )
            self.allow_local_check = QCheckBox("Allow local/private network URL")
            self.allow_local_check.setToolTip(
                "Local network access is off by default. Saved file captures are always allowed."
            )
            controls.addWidget(self.media_check)
            controls.addWidget(self.allow_local_check)
            controls.addStretch(1)
            self.stop_button = QPushButton("Stop")
            self.stop_button.setIcon(icon("stop"))
            self.stop_button.setEnabled(False)
            self.stop_button.clicked.connect(self.stop_requested.emit)
            self.start_button = QPushButton("Start diagnosis")
            self.start_button.setProperty("variant", "primary")
            self.start_button.setProperty("size", "large")
            self.start_button.setIcon(icon("play", "#ffffff"))
            self.start_button.clicked.connect(self.start_requested.emit)
            controls.addWidget(self.stop_button)
            controls.addWidget(self.start_button)
            layout.addLayout(controls)

            helper = QLabel(
                "Saved captures are analyzed offline. Network URLs are validated before any request; "
                "local/private addresses stay blocked unless enabled above."
            )
            helper.setObjectName("helperText")
            helper.setWordWrap(True)
            layout.addWidget(helper)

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

        def live_capture_seconds(self) -> int:
            return self.live_capture_spin.value()

        def set_live_capture_seconds(self, seconds: int) -> None:
            self.live_capture_spin.setValue(max(1, min(300, int(seconds))))

        def set_running(self, running: bool) -> None:
            self.start_button.setEnabled(not running)
            self.start_button.setText("Analyzing…" if running else "Start diagnosis")
            self.stop_button.setEnabled(running)
            self.source_edit.setEnabled(not running)
            self.browse_button.setEnabled(not running)
            self.allow_local_check.setEnabled(not running)
            self.media_check.setEnabled(not running)
            self.live_capture_spin.setEnabled(not running)
else:

    class StreamInputWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
