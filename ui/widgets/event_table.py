from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QColor, QFont
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QComboBox,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QLineEdit,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    COLUMNS = ("Time", "Severity", "Code", "Category", "PID", "Track", "Description", "Event ID")
    SEVERITY_COLORS = {
        "critical": "#b91c1c",
        "error": "#dc2626",
        "warning": "#b45309",
        "info": "#1d4ed8",
    }

    class EventTableWidget(QWidget):
        event_selected = Signal(object)

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)
            filter_row = QHBoxLayout()
            filter_row.setSpacing(8)
            self.filter_edit = QLineEdit()
            self.filter_edit.setClearButtonEnabled(True)
            self.filter_edit.setPlaceholderText("Filter by code, category, description, or ID…")
            self.severity_combo = QComboBox()
            self.severity_combo.addItem("All severities", "")
            self.severity_combo.addItem("Critical & error", "critical_error")
            self.severity_combo.addItem("Warnings", "warning")
            self.severity_combo.addItem("Info", "info")
            self.severity_combo.currentIndexChanged.connect(self._apply_filter)
            self.clear_button = QPushButton("Clear")
            self.clear_button.setProperty("variant", "ghost")
            self.clear_button.clicked.connect(self._clear_filters)
            self.count_label = QLabel("No events recorded")
            self.count_label.setObjectName("helperText")
            self.filter_edit.textChanged.connect(self._apply_filter)
            filter_row.addWidget(self.filter_edit, 1)
            filter_row.addWidget(self.severity_combo)
            filter_row.addWidget(self.clear_button)
            filter_row.addWidget(self.count_label)
            layout.addLayout(filter_row)
            self.table = QTableWidget(0, len(COLUMNS))
            self.table.setHorizontalHeaderLabels(COLUMNS)
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.table.setAlternatingRowColors(True)
            self.table.verticalHeader().setVisible(False)
            self.table.verticalHeader().setDefaultSectionSize(38)
            header = self.table.horizontalHeader()
            for column in range(len(COLUMNS)):
                mode = (
                    QHeaderView.ResizeMode.Stretch
                    if column == 6
                    else QHeaderView.ResizeMode.ResizeToContents
                )
                header.setSectionResizeMode(column, mode)
            self.table.itemSelectionChanged.connect(self._emit_selection)
            self.table.doubleClicked.connect(lambda _: self._emit_selection())
            layout.addWidget(self.table, 1)
            self.empty_label = QLabel()
            self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.empty_label.setObjectName("mutedText")
            self.empty_label.setWordWrap(True)
            layout.addWidget(self.empty_label, 1)
            self._events: list[dict[str, Any]] = []
            self._visible_events: list[dict[str, Any]] = []
            self._apply_filter()

        def set_events(self, events: list[dict[str, Any]]) -> None:
            self._events = [dict(event) for event in events]
            self._apply_filter()

        def events(self) -> list[dict[str, Any]]:
            return list(self._events)

        def _clear_filters(self) -> None:
            self.filter_edit.clear()
            self.severity_combo.setCurrentIndex(0)

        def _matches_severity(self, event: dict[str, Any]) -> bool:
            wanted = str(self.severity_combo.currentData() or "")
            if not wanted:
                return True
            severity = str(event.get("severity", "")).lower()
            if wanted == "critical_error":
                return severity in {"critical", "error"}
            return severity == wanted

        def _matches(self, event: dict[str, Any], needle: str) -> bool:
            if not self._matches_severity(event):
                return False
            if not needle:
                return True
            haystack = " ".join(
                str(event.get(key, ""))
                for key in ("code", "category", "severity", "description", "event_id", "track")
            ).lower()
            return needle in haystack

        def _apply_filter(self, *_args: Any) -> None:
            needle = self.filter_edit.text().strip().lower()
            self._visible_events = [event for event in self._events if self._matches(event, needle)]
            self.table.setRowCount(len(self._visible_events))
            for row, event in enumerate(self._visible_events):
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
                    if column == 1:
                        severity = str(value).lower()
                        color = SEVERITY_COLORS.get(severity)
                        if color:
                            item.setForeground(QColor(color))
                        font = QFont(item.font())
                        font.setWeight(QFont.Weight.DemiBold)
                        item.setFont(font)
                    elif column == 2:
                        font = QFont(item.font())
                        font.setWeight(QFont.Weight.DemiBold)
                        item.setFont(font)
                    self.table.setItem(row, column, item)
            has_rows = bool(self._visible_events)
            self.table.setVisible(has_rows)
            self.empty_label.setVisible(not has_rows)
            if has_rows:
                suffix = " matching filters" if needle or self.severity_combo.currentData() else ""
                self.count_label.setText(f"{len(self._visible_events)} of {len(self._events)} events{suffix}")
            elif self._events:
                self.empty_label.setText("No events match the current filters.")
                self.count_label.setText(f"0 of {len(self._events)} events")
            else:
                self.empty_label.setText("No events were recorded for this diagnosis.")
                self.count_label.setText("No events recorded")

        def _emit_selection(self) -> None:
            rows = {index.row() for index in self.table.selectedIndexes()}
            if len(rows) != 1:
                return
            row = rows.pop()
            if 0 <= row < len(self._visible_events):
                self.event_selected.emit(self._visible_events[row])
else:

    class EventTableWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
