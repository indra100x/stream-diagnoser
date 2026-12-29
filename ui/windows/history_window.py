from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT


def format_history_time(timestamp: float) -> str:
    if not timestamp:
        return "—"
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return "—"


if QT_AVAILABLE:
    from PySide6.QtCore import Qt, QTimer, Signal
    from PySide6.QtGui import QColor, QFont
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QFileDialog,
        QFrame,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    from ui.icons import icon

    COLUMNS = ("Session", "Created", "Source", "Protocol", "Mode", "State", "Health", "Events", "Findings")

    class HistoryPage(QWidget):
        session_selected = Signal(str)

        def __init__(self, controller: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self.controller = controller
            self._summaries: list[Any] = []
            self._refresh_timer = QTimer(self)
            self._refresh_timer.setSingleShot(True)
            self._refresh_timer.setInterval(250)
            self._refresh_timer.timeout.connect(self.refresh)
            self.setObjectName("page")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(28, 22, 28, 22)
            layout.setSpacing(12)

            title = QLabel("Session history")
            title.setObjectName("pageTitle")
            subtitle = QLabel(
                "Only redacted session reports and metadata are stored locally. No media is stored by default."
            )
            subtitle.setObjectName("pageSubtitle")
            subtitle.setWordWrap(True)
            layout.addWidget(title)
            layout.addWidget(subtitle)

            toolbar = QFrame()
            toolbar.setObjectName("toolbarCard")
            toolbar_layout = QHBoxLayout(toolbar)
            toolbar_layout.setContentsMargins(10, 10, 10, 10)
            toolbar_layout.setSpacing(8)
            self.search_edit = QLineEdit()
            self.search_edit.setClearButtonEnabled(True)
            self.search_edit.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
            self.search_edit.setPlaceholderText("Search session ID, source, or protocol…")
            self.search_edit.returnPressed.connect(self.refresh)
            self.search_edit.textChanged.connect(lambda _: self._refresh_timer.start())
            refresh_button = QPushButton("Refresh")
            refresh_button.setIcon(icon("refresh"))
            refresh_button.clicked.connect(self.refresh)
            toolbar_layout.addWidget(self.search_edit, 1)
            toolbar_layout.addWidget(refresh_button)
            layout.addWidget(toolbar)

            actions = QHBoxLayout()
            actions.setSpacing(8)
            self.open_button = QPushButton("Open analysis")
            self.open_button.setProperty("variant", "primary")
            self.open_button.setIcon(icon("analysis", "#ffffff"))
            self.open_button.clicked.connect(self._open_selected)
            self.export_json_button = QPushButton("Export JSON…")
            self.export_json_button.setIcon(icon("save"))
            self.export_json_button.clicked.connect(lambda: self._export("json"))
            self.export_html_button = QPushButton("Export HTML…")
            self.export_html_button.setIcon(icon("save"))
            self.export_html_button.clicked.connect(lambda: self._export("html"))
            self.delete_button = QPushButton("Delete")
            self.delete_button.setProperty("variant", "danger")
            self.delete_button.setIcon(icon("trash", "#b91c1c"))
            self.delete_button.clicked.connect(self._delete_selected)
            actions.addWidget(self.open_button)
            actions.addWidget(self.export_json_button)
            actions.addWidget(self.export_html_button)
            actions.addStretch(1)
            actions.addWidget(self.delete_button)
            layout.addLayout(actions)

            self.table = QTableWidget(0, len(COLUMNS))
            self.table.setHorizontalHeaderLabels(COLUMNS)
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.table.setAlternatingRowColors(True)
            self.table.setShowGrid(False)
            self.table.verticalHeader().setVisible(False)
            self.table.verticalHeader().setDefaultSectionSize(38)
            header = self.table.horizontalHeader()
            for column in range(len(COLUMNS)):
                mode = (
                    QHeaderView.ResizeMode.Stretch
                    if column == 2
                    else QHeaderView.ResizeMode.ResizeToContents
                )
                header.setSectionResizeMode(column, mode)
            header.setStretchLastSection(False)
            self.table.itemSelectionChanged.connect(self._update_buttons)
            self.table.doubleClicked.connect(lambda _: self._open_selected())
            layout.addWidget(self.table, 1)

            self.empty_label = QLabel()
            self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.empty_label.setObjectName("mutedText")
            self.empty_label.setWordWrap(True)
            self.empty_label.setMinimumHeight(240)
            layout.addWidget(self.empty_label, 1)

            self.status_label = QLabel("")
            self.status_label.setObjectName("helperText")
            layout.addWidget(self.status_label)
            self._update_buttons()
            self.refresh()

        def refresh(self) -> None:
            self._refresh_timer.stop()
            query = self.search_edit.text().strip() or None
            self._summaries = self.controller.history(query=query)
            self.table.setRowCount(len(self._summaries))
            for row, summary in enumerate(self._summaries):
                score = "—" if summary.health_score is None else f"{summary.health_score:.1f}"
                session_id = str(summary.session_id)
                values = (
                    session_id[:8],
                    format_history_time(summary.created_at),
                    summary.source_redacted,
                    summary.protocol or "—",
                    summary.mode or "—",
                    summary.state or "—",
                    score,
                    str(summary.observation_count),
                    str(summary.finding_count),
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setToolTip(session_id if column == 0 else value)
                    if column == 0:
                        item.setData(Qt.ItemDataRole.UserRole, session_id)
                    if column == 6 and summary.health_score is not None:
                        color = (
                            QColor("#059669")
                            if summary.health_score >= 80
                            else QColor("#d97706")
                            if summary.health_score >= 55
                            else QColor("#dc2626")
                        )
                        item.setForeground(color)
                        font = QFont(item.font())
                        font.setWeight(QFont.Weight.DemiBold)
                        item.setFont(font)
                    self.table.setItem(row, column, item)
            has_rows = bool(self._summaries)
            self.table.setVisible(has_rows)
            self.empty_label.setVisible(not has_rows)
            if has_rows:
                suffix = f" matching “{query}”" if query else ""
                self.status_label.setText(f"{len(self._summaries)} session(s){suffix}")
            elif query:
                self.empty_label.setText(
                    "No sessions match your search.\nTry a different session ID, source, or protocol."
                )
                self.status_label.setText("0 sessions")
            else:
                self.empty_label.setText(
                    "No sessions yet.\nRun a diagnosis from the Dashboard to create your first redacted report."
                )
                self.status_label.setText("0 sessions")
            self._update_buttons()

        def _selected_id(self) -> str | None:
            rows = {index.row() for index in self.table.selectedIndexes()}
            if len(rows) != 1:
                return None
            row = rows.pop()
            item = self.table.item(row, 0)
            if item is None:
                return None
            value = item.data(Qt.ItemDataRole.UserRole)
            return str(value) if value else item.text()

        def _update_buttons(self) -> None:
            has_selection = self._selected_id() is not None
            for button in (
                self.open_button,
                self.export_json_button,
                self.export_html_button,
                self.delete_button,
            ):
                button.setEnabled(has_selection)

        def _open_selected(self) -> None:
            session_id = self._selected_id()
            if not session_id:
                return
            session = self.controller.sessions.get_session(session_id)
            if session is None:
                QMessageBox.warning(self, "Session unavailable", "The stored session report could not be loaded.")
                return
            self.session_selected.emit(session_id)

        def _export(self, kind: str) -> None:
            session_id = self._selected_id()
            if not session_id:
                QMessageBox.information(self, "Select a session", "Select a session row first.")
                return
            suffix = "json" if kind == "json" else "html"
            path, _ = QFileDialog.getSaveFileName(
                self,
                f"Export {suffix.upper()} report",
                f"{session_id}.{suffix}",
                "JSON (*.json)" if kind == "json" else "HTML (*.html)",
            )
            if not path:
                return
            try:
                if kind == "json":
                    self.controller.export_session(session_id, json_path=path)
                else:
                    self.controller.export_session(session_id, html_path=path)
            except (KeyError, OSError, ValueError) as exc:
                QMessageBox.warning(self, "Export failed", str(exc))
            else:
                self.status_label.setText(f"Exported {Path(path).name}")

        def _delete_selected(self) -> None:
            session_id = self._selected_id()
            if not session_id:
                return
            if (
                QMessageBox.question(
                    self, "Delete session", "Delete this stored session report?"
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            deleted = self.controller.delete_history(session_id)
            self.refresh()
            self.status_label.setText("Session deleted." if deleted else "Session was not found.")
else:

    class HistoryPage:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
