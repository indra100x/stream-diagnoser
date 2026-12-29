from __future__ import annotations

from pathlib import Path
from typing import Any

from storage.settings import AppSettings, SettingsError
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QSpinBox,
        QVBoxLayout,
        QWidget,
    )

    from ui.icons import icon

    class SettingsWindow(QWidget):
        settings_saved = Signal(object)

        def __init__(self, controller: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self.controller = controller
            self._database_path = str(controller.database.path)
            self.setObjectName("page")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(28, 22, 28, 22)
            layout.setSpacing(12)

            title = QLabel("Settings")
            title.setObjectName("pageTitle")
            subtitle = QLabel(
                "Settings are stored locally. No media is stored by default; changing the database "
                "path requires editing the settings file and restarting the application."
            )
            subtitle.setObjectName("pageSubtitle")
            subtitle.setWordWrap(True)
            layout.addWidget(title)
            layout.addWidget(subtitle)

            scroll = QScrollArea()
            scroll.setObjectName("pageScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            content = QWidget()
            content.setObjectName("scrollContent")
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(0, 0, 0, 0)
            content_layout.setSpacing(12)

            self.allow_local_check = QCheckBox("Allow local/private network URLs by default")
            self.media_check = QCheckBox("Run media probe / decode checks by default")
            self.retention_spin = QSpinBox()
            self.retention_spin.setRange(0, 3650)
            self.retention_spin.setSuffix(" days")
            self.retention_spin.setSpecialValueText("Keep all")
            self.default_mode_combo = QComboBox()
            for mode in ("auto", "offline", "live"):
                self.default_mode_combo.addItem(mode, mode)
            self.live_capture_spin = QSpinBox()
            self.live_capture_spin.setRange(1, 300)
            self.live_capture_spin.setSuffix(" seconds")
            self.ffmpeg_edit = QLineEdit()
            self.ffmpeg_edit.setPlaceholderText("ffmpeg")
            self.ffprobe_edit = QLineEdit()
            self.ffprobe_edit.setPlaceholderText("ffprobe")
            self.database_edit = QLineEdit()
            self.database_edit.setReadOnly(True)

            content_layout.addWidget(
                self._build_section(
                    "Network & safety",
                    "Network access is opt-in for local/private addresses. Saved file captures are always allowed.",
                    (
                        (
                            "Local/private URLs",
                            self._with_helper(
                                self.allow_local_check,
                                "When off, localhost, LAN, and private network URLs stay blocked.",
                            ),
                        ),
                        (
                            "Media checks",
                            self._with_helper(
                                self.media_check,
                                "Adds FFprobe and decoder checks to the default analysis.",
                            ),
                        ),
                        (
                            "Default mode",
                            self._with_helper(
                                self.default_mode_combo,
                                "Suggested mode for new diagnoses.",
                            ),
                        ),
                        (
                            "Live capture limit",
                            self._with_helper(
                                self.live_capture_spin,
                                "Live stream URLs stop after this many seconds, then the captured portion is analyzed.",
                            ),
                        ),
                    ),
                )
            )
            content_layout.addWidget(
                self._build_section(
                    "History & storage",
                    "Session reports and events are stored in a local SQLite database; media files are never copied.",
                    (
                        (
                            "History retention",
                            self._with_helper(
                                self.retention_spin,
                                "Older sessions are pruned on startup and after saving. Choose “Keep all” to disable pruning.",
                            ),
                        ),
                        (
                            "History database",
                            self._with_helper(
                                self.database_edit,
                                "Local path to the redacted session history database.",
                            ),
                        ),
                    ),
                )
            )

            ffmpeg_row = QHBoxLayout()
            ffmpeg_row.setSpacing(6)
            ffmpeg_row.addWidget(self.ffmpeg_edit, 1)
            ffmpeg_browse = QPushButton("Browse…")
            ffmpeg_browse.setProperty("variant", "ghost")
            ffmpeg_browse.clicked.connect(self._browse_ffmpeg)
            ffmpeg_row.addWidget(ffmpeg_browse)
            ffprobe_row = QHBoxLayout()
            ffprobe_row.setSpacing(6)
            ffprobe_row.addWidget(self.ffprobe_edit, 1)
            ffprobe_browse = QPushButton("Browse…")
            ffprobe_browse.setProperty("variant", "ghost")
            ffprobe_browse.clicked.connect(self._browse_ffprobe)
            ffprobe_row.addWidget(ffprobe_browse)
            content_layout.addWidget(
                self._build_section(
                    "External tools",
                    "Paths can be command names found on PATH or absolute executable paths. Run scripts/env_check.py to verify capabilities.",
                    (
                        ("FFmpeg executable", ffmpeg_row),
                        ("FFprobe executable", ffprobe_row),
                    ),
                )
            )

            footer = QHBoxLayout()
            footer.setSpacing(10)
            self.restore_button = QPushButton("Restore defaults")
            self.restore_button.setIcon(icon("reset"))
            self.restore_button.clicked.connect(self._restore_defaults)
            self.save_button = QPushButton("Save settings")
            self.save_button.setProperty("variant", "primary")
            self.save_button.setIcon(icon("save", "#ffffff"))
            self.save_button.clicked.connect(self._save)
            footer.addWidget(self.restore_button)
            footer.addStretch(1)
            footer.addWidget(self.save_button)
            content_layout.addStretch(1)
            scroll.setWidget(content)
            layout.addWidget(scroll, 1)
            layout.addLayout(footer)
            self.status_label = QLabel("")
            self.status_label.setObjectName("helperText")
            layout.addWidget(self.status_label)
            self.load_settings(controller.settings)

        @staticmethod
        def _with_helper(control: Any, text: str) -> QWidget:
            container = QWidget()
            container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            layout = QVBoxLayout(container)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)
            layout.addWidget(control)
            helper = QLabel(text)
            helper.setObjectName("helperText")
            helper.setWordWrap(True)
            layout.addWidget(helper)
            return container

        @staticmethod
        def _build_section(title: str, description: str, rows: Any) -> QFrame:
            card = QFrame()
            card.setObjectName("panelCard")
            card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            layout = QVBoxLayout(card)
            layout.setContentsMargins(16, 10, 16, 10)
            layout.setSpacing(5)
            heading = QLabel(title)
            heading.setObjectName("panelTitle")
            layout.addWidget(heading)
            desc = QLabel(description)
            desc.setObjectName("helperText")
            desc.setWordWrap(True)
            layout.addWidget(desc)
            form = QFormLayout()
            form.setContentsMargins(0, 2, 0, 0)
            form.setHorizontalSpacing(18)
            form.setVerticalSpacing(6)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            for label, field in rows:
                if isinstance(field, QWidget):
                    form.addRow(label, field)
                else:
                    form.addRow(label, field)
            layout.addLayout(form)
            return card

        def _browse_ffmpeg(self) -> None:
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose FFmpeg executable", str(Path(self.ffmpeg_edit.text()).parent)
            )
            if path:
                self.ffmpeg_edit.setText(path)

        def _browse_ffprobe(self) -> None:
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose FFprobe executable", str(Path(self.ffprobe_edit.text()).parent)
            )
            if path:
                self.ffprobe_edit.setText(path)

        def load_settings(self, settings: AppSettings) -> None:
            self.allow_local_check.setChecked(settings.allow_local)
            self.media_check.setChecked(settings.media_enabled)
            self.retention_spin.setValue(settings.retention_days)
            index = self.default_mode_combo.findData(settings.default_mode)
            if index >= 0:
                self.default_mode_combo.setCurrentIndex(index)
            self.live_capture_spin.setValue(settings.live_capture_seconds)
            self.ffmpeg_edit.setText(settings.ffmpeg_path)
            self.ffprobe_edit.setText(settings.ffprobe_path)
            self.database_edit.setText(self._database_path)
            self.status_label.setText("")
            self.status_label.setVisible(False)

        def _restore_defaults(self) -> None:
            self.load_settings(AppSettings(database_path=self._database_path))
            self.status_label.setText("Defaults loaded. Choose Save settings to apply them.")
            self.status_label.setVisible(True)

        def _save(self) -> None:
            try:
                settings = AppSettings(
                    allow_local=self.allow_local_check.isChecked(),
                    media_enabled=self.media_check.isChecked(),
                    retention_days=self.retention_spin.value(),
                    ffmpeg_path=self.ffmpeg_edit.text().strip(),
                    ffprobe_path=self.ffprobe_edit.text().strip(),
                    database_path=self._database_path,
                    default_mode=str(self.default_mode_combo.currentData()),
                    live_capture_seconds=self.live_capture_spin.value(),
                )
                self.controller.update_settings(settings)
            except (SettingsError, OSError) as exc:
                QMessageBox.warning(self, "Settings were not saved", str(exc))
                return
            self.status_label.setText("Settings saved.")
            self.status_label.setVisible(True)
            self.settings_saved.emit(settings)
else:

    class SettingsWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
