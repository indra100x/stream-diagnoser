from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QPointF, QRectF, Qt, Signal
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import QToolTip, QWidget

    SEVERITY_COLORS = {
        "critical": QColor("#dc2626"),
        "error": QColor("#ef4444"),
        "warning": QColor("#f59e0b"),
        "info": QColor("#3b82f6"),
    }
    DEFAULT_COLOR = QColor("#64748b")

    class TimelineWidget(QWidget):
        event_selected = Signal(object)

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setMinimumHeight(90)
            self.setMouseTracking(True)
            self._events: list[dict[str, Any]] = []
            self._markers: list[tuple[QRectF, dict[str, Any]]] = []
            self._hover_index: int | None = None
            self._selected_index: int | None = None

        def set_events(self, events: list[dict[str, Any]]) -> None:
            self._events = [dict(event) for event in events if event.get("start_time") is not None]
            self._markers = []
            self._hover_index = None
            self._selected_index = None
            self.setToolTip("")
            self.update()

        def _time_range(self) -> tuple[float, float] | None:
            if not self._events:
                return None
            starts = [float(event["start_time"]) for event in self._events]
            ends = [
                float(event["end_time"]) if event.get("end_time") is not None else float(event["start_time"])
                for event in self._events
            ]
            low = min(min(starts), min(ends))
            high = max(max(starts), max(ends))
            if high <= low:
                high = low + 0.5
            return low, high

        def paintEvent(self, event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#ffffff"))
            width = max(1.0, float(self.width()))
            height = max(1.0, float(self.height()))
            self._markers = []
            bounds = self._time_range()
            if bounds is None:
                painter.setPen(QColor("#64748b"))
                painter.drawText(
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter,
                    "No timed events recorded in this diagnosis.",
                )
                painter.end()
                return

            low, high = bounds
            span = high - low
            left = 46.0
            right = width - 28.0
            top = 34.0
            bottom = height - 32.0
            mid = (top + bottom) / 2
            usable = max(1.0, right - left)

            painter.setFont(self.font())
            painter.setPen(QColor("#64748b"))
            painter.drawText(
                QRectF(left, 8, right - left, 18),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{len(self._events)} timed event(s) · click a marker to inspect",
            )
            painter.setPen(QColor("#f1f5f9"))
            for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
                x = left + usable * fraction
                painter.drawLine(int(x), int(top), int(x), int(bottom))
            painter.setPen(QPen(QColor("#cbd5e1"), 1))
            painter.drawLine(int(left), int(mid), int(right), int(mid))

            for index, item in enumerate(self._events):
                start = float(item["start_time"])
                end = float(item.get("end_time") or start)
                x = left + (start - low) / span * usable
                marker_width = max(5.0, (max(end, start) - start) / span * usable)
                color = SEVERITY_COLORS.get(str(item.get("severity", "")).lower(), DEFAULT_COLOR)
                jitter = (index % 3 - 1) * 7.0
                rect = QRectF(x, mid - 15 + jitter, min(marker_width, max(5.0, usable - (x - left))), 30)
                if rect.right() > right:
                    rect.setWidth(max(5.0, right - rect.left()))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(rect, 4, 4)
                if index == self._selected_index:
                    painter.setPen(QPen(QColor("#0f172a"), 2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 5, 5)
                elif index == self._hover_index:
                    painter.setPen(QPen(QColor("#ffffff"), 2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)
                self._markers.append((rect, item))

            painter.setPen(QColor("#64748b"))
            painter.setFont(self.font())
            for fraction, value in ((0.0, low), (0.5, (low + high) / 2), (1.0, high)):
                x = left + usable * fraction
                label = f"{value:.1f}s"
                if fraction == 0.0:
                    painter.drawText(
                        QRectF(0, height - 24, left + 24, 18),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        label,
                    )
                elif fraction == 0.5:
                    painter.drawText(
                        QRectF(x - 36, height - 24, 72, 18),
                        Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                        label,
                    )
                else:
                    painter.drawText(
                        QRectF(right - 64, height - 24, 64, 18),
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                        label,
                    )
            painter.end()

        def _marker_at(self, pos: QPointF) -> int | None:
            for index in range(len(self._markers) - 1, -1, -1):
                rect, _ = self._markers[index]
                if rect.adjusted(-4, -4, 4, 4).contains(pos):
                    return index
            return None

        def mouseMoveEvent(self, event: Any) -> None:
            index = self._marker_at(event.position())
            if index != self._hover_index:
                self._hover_index = index
                if index is not None:
                    item = self._markers[index][1]
                    self.setToolTip(str(item.get("description", item.get("code", ""))))
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                else:
                    self.setToolTip("")
                    self.unsetCursor()
                self.update()
            super().mouseMoveEvent(event)

        def leaveEvent(self, event: Any) -> None:
            self._hover_index = None
            self.unsetCursor()
            self.setToolTip("")
            self.update()
            super().leaveEvent(event)

        def mousePressEvent(self, event: Any) -> None:
            index = self._marker_at(event.position())
            if index is not None:
                self._selected_index = index
                item = self._markers[index][1]
                self.update()
                self.event_selected.emit(item)
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    str(item.get("description", "")),
                )
                return
            super().mousePressEvent(event)
else:

    class TimelineWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
