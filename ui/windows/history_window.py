from __future__ import annotations

from pathlib import Path
from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    COLUMNS = ("Session", "Created", "Source", "Protocol", "Mode", "State", "Health", "Events", "Findings")

    class HistoryPage(QWidget):
        session_selected = Signal(str)

        def __init__(self, controller: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self.controller = controller
            self._summaries: list[Any] = []
            layout = QVBoxLayout(self)
            title = QLabel("Session history")
            title.setObjectName("pageTitle")
            layout.addWidget(title)
            layout.addWidget(QLabel("Only redacted session reports and metadata are stored. No media is stored by default."))
            controls = QHBoxLayout()
            self.search_edit = QLineEdit()
            self.search_edit.setPlaceholderText("Search session ID, source, or protocol")
            self.search_edit.returnPressed.connect(self.refresh)
            refresh_button = QPushButton("Refresh")
            refresh_button.clicked.connect(self.refresh)
            self.open_button = QPushButton("Open")
            self.open_button.clicked.connect(self._open_selected)
            self.export_json_button = QPushButton("Export JSON…")
            self.export_json_button.clicked.connect(lambda: self._export("json"))
            self.export_html_button = QPushButton("Export HTML…")
            self.export_html_button.clicked.connect(lambda: self._export("html"))
            self.delete_button = QPushButton("Delete")
            self.delete_button.clicked.connect(self._delete_selected)
            controls.addWidget(self.search_edit, 1)
            controls.addWidget(refresh_button)
            controls.addWidget(self.open_button)
            controls.addWidget(self.export_json_button)
            controls.addWidget(self.export_html_button)
            controls.addWidget(self.delete_button)
            layout.addLayout(controls)
            self.table = QTableWidget(0, len(COLUMNS))
            self.table.setHorizontalHeaderLabels(COLUMNS)
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.table.verticalHeader().setVisible(False)
            self.table.horizontalHeader().setStretchLastSection(True)
            self.table.doubleClicked.connect(lambda _: self._open_selected())
            layout.addWidget(self.table, 1)
            self.status_label = QLabel("")
            layout.addWidget(self.status_label)

        def refresh(self) -> None:
            query = self.search_edit.text().strip() or None
            self._summaries = self.controller.history(query=query)
            self.table.setRowCount(len(self._summaries))
            for row, summary in enumerate(self._summaries):
                score = "—" if summary.health_score is None else f"{summary.health_score:.1f}"
                values = (
                    summary.session_id,
                    f"{summary.created_at:.0f}" if summary.created_at else "—",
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
                    item.setToolTip(value)
                    self.table.setItem(row, column, item)
            self.status_label.setText(f"{len(self._summaries)} session(s)")

        def _selected_id(self) -> str | None:
            rows = {index.row() for index in self.table.selectedIndexes()}
            if len(rows) != 1:
                return None
            row = rows.pop()
            item = self.table.item(row, 0)
            return item.text() if item is not None else None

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
            if QMessageBox.question(self, "Delete session", "Delete this stored session report?") != QMessageBox.StandardButton.Yes:
                return
            self.controller.delete_history(session_id)
            self.refresh()
else:

    class HistoryPage:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
