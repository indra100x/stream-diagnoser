from __future__ import annotations

from typing import Any

from storage.settings import AppSettings, SettingsError
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QFormLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QSpinBox,
        QVBoxLayout,
        QWidget,
    )

    class SettingsWindow(QWidget):
        settings_saved = Signal(object)

        def __init__(self, controller: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self.controller = controller
            layout = QVBoxLayout(self)
            title = QLabel("Settings")
            title.setObjectName("pageTitle")
            layout.addWidget(title)
            note = QLabel(
                "Settings are stored locally. No media is stored by default. Changing the database path "
                "takes effect after restarting the application."
            )
            note.setWordWrap(True)
            layout.addWidget(note)
            form = QFormLayout()
            self.allow_local_check = QCheckBox("Allow local/private network URLs by default")
            self.media_check = QCheckBox("Run media probe/decode checks by default")
            self.retention_spin = QSpinBox()
            self.retention_spin.setRange(0, 3650)
            self.retention_spin.setSuffix(" days")
            self.retention_spin.setSpecialValueText("Keep all")
            self.default_mode_combo = QComboBox()
            for mode in ("auto", "offline", "live"):
                self.default_mode_combo.addItem(mode, mode)
            self.ffmpeg_edit = QLineEdit()
            self.ffprobe_edit = QLineEdit()
            self.database_edit = QLineEdit()
            self.database_edit.setReadOnly(True)
            form.addRow("Local network access", self.allow_local_check)
            form.addRow("Media checks", self.media_check)
            form.addRow("History retention", self.retention_spin)
            form.addRow("Default mode", self.default_mode_combo)
            form.addRow("FFmpeg path", self.ffmpeg_edit)
            form.addRow("FFprobe path", self.ffprobe_edit)
            form.addRow("History database", self.database_edit)
            layout.addLayout(form)
            self.save_button = QPushButton("Save settings")
            self.save_button.clicked.connect(self._save)
            layout.addWidget(self.save_button)
            self.status_label = QLabel("")
            layout.addWidget(self.status_label)
            layout.addStretch(1)
            self.load_settings(controller.settings)

        def load_settings(self, settings: AppSettings) -> None:
            self.allow_local_check.setChecked(settings.allow_local)
            self.media_check.setChecked(settings.media_enabled)
            self.retention_spin.setValue(settings.retention_days)
            index = self.default_mode_combo.findData(settings.default_mode)
            if index >= 0:
                self.default_mode_combo.setCurrentIndex(index)
            self.ffmpeg_edit.setText(settings.ffmpeg_path)
            self.ffprobe_edit.setText(settings.ffprobe_path)
            self.database_edit.setText(str(self.controller.database.path))

        def _save(self) -> None:
            try:
                settings = AppSettings(
                    allow_local=self.allow_local_check.isChecked(),
                    media_enabled=self.media_check.isChecked(),
                    retention_days=self.retention_spin.value(),
                    ffmpeg_path=self.ffmpeg_edit.text().strip(),
                    ffprobe_path=self.ffprobe_edit.text().strip(),
                    database_path=str(self.controller.database.path),
                    default_mode=str(self.default_mode_combo.currentData()),
                )
                self.controller.update_settings(settings)
            except (SettingsError, OSError) as exc:
                QMessageBox.warning(self, "Settings were not saved", str(exc))
                return
            self.status_label.setText("Settings saved.")
            self.settings_saved.emit(settings)
else:

    class SettingsWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
