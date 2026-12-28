from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    COLUMNS = ("Time", "Severity", "Code", "Category", "PID", "Track", "Description", "Event ID")

    class EventTableWidget(QWidget):
        event_selected = Signal(object)

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            filter_row = QHBoxLayout()
            self.filter_edit = QLineEdit()
            self.filter_edit.setPlaceholderText("Filter events by code, category, description, or ID")
            self.count_label = QLabel("No events recorded")
            self.filter_edit.textChanged.connect(self._apply_filter)
            filter_row.addWidget(QLabel("Filter"))
            filter_row.addWidget(self.filter_edit, 1)
            filter_row.addWidget(self.count_label)
            layout.addLayout(filter_row)
            self.table = QTableWidget(0, len(COLUMNS))
            self.table.setHorizontalHeaderLabels(COLUMNS)
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.table.verticalHeader().setVisible(False)
            self.table.horizontalHeader().setStretchLastSection(True)
            self.table.itemSelectionChanged.connect(self._emit_selection)
            layout.addWidget(self.table)
            self._events: list[dict[str, Any]] = []

        def set_events(self, events: list[dict[str, Any]]) -> None:
            self._events = [dict(event) for event in events]
            self._apply_filter()

        def events(self) -> list[dict[str, Any]]:
            return list(self._events)

        def _matches(self, event: dict[str, Any], needle: str) -> bool:
            if not needle:
                return True
            haystack = " ".join(
                str(event.get(key, "")) for key in ("code", "category", "severity", "description", "event_id", "track")
            ).lower()
            return needle in haystack

        def _apply_filter(self) -> None:
            needle = self.filter_edit.text().strip().lower()
            visible = [event for event in self._events if self._matches(event, needle)]
            self.table.setRowCount(len(visible))
            for row, event in enumerate(visible):
                start = event.get("start_time")
                end = event.get("end_time")
                if start is None:
                    time_text = "—"
                elif end is not None and end != start:
                    time_text = f"{float(start):.3f}–{float(end):.3f}s"
                else:
                    time_text = f"{float(start):.3f}s"
                values = (
                    time_text,
                    event.get("severity", ""),
                    event.get("code", ""),
                    event.get("category", ""),
                    "" if event.get("pid") is None else str(event.get("pid")),
                    event.get("track") or "",
                    event.get("description", ""),
                    event.get("event_id", ""),
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    item.setToolTip(str(value))
                    self.table.setItem(row, column, item)
            if self._events:
                suffix = " matching filter" if needle else ""
                self.count_label.setText(f"{len(visible)} of {len(self._events)} events{suffix}")
            else:
                self.count_label.setText("No events recorded")

        def _emit_selection(self) -> None:
            rows = {index.row() for index in self.table.selectedIndexes()}
            if len(rows) != 1:
                return
            row = rows.pop()
            if 0 <= row < self.table.rowCount():
                item = self.table.item(row, len(COLUMNS) - 1)
                if item is not None:
                    event_id = item.text()
                    for event in self._events:
                        if event.get("event_id") == event_id:
                            self.event_selected.emit(event)
                            break
else:

    class EventTableWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
