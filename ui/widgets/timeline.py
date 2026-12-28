from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QRectF, Qt, Signal
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import QToolTip, QWidget

    SEVERITY_COLORS = {
        "critical": QColor("#d64545"),
        "error": QColor("#d64545"),
        "warning": QColor("#c98a1b"),
        "info": QColor("#3b82c4"),
    }

    class TimelineWidget(QWidget):
        event_selected = Signal(object)

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setMinimumHeight(110)
            self._events: list[dict[str, Any]] = []
            self._markers: list[tuple[QRectF, dict[str, Any]]] = []

        def set_events(self, events: list[dict[str, Any]]) -> None:
            self._events = [dict(event) for event in events if event.get("start_time") is not None]
            self.update()

        def _time_range(self) -> tuple[float, float] | None:
            starts = [float(event["start_time"]) for event in self._events]
            ends = [float(event["end_time"]) if event.get("end_time") is not None else float(event["start_time"]) for event in self._events]
            if not starts:
                return None
            low, high = min(starts), max(max(ends), min(starts) + 0.5)
            if high <= low:
                high = low + 0.5
            return low, high

        def paintEvent(self, event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#f7f8fa"))
            width = max(1, self.width())
            mid = self.height() / 2
            painter.setPen(QPen(QColor("#c7ccd4"), 1))
            painter.drawLine(40, int(mid), width - 20, int(mid))
            bounds = self._time_range()
            self._markers = []
            if bounds is None:
                painter.setPen(QColor("#666"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No timed events recorded")
                painter.end()
                return
            low, high = bounds
            span = high - low
            usable = max(1, width - 60)
            for event in self._events:
                start = float(event["start_time"])
                end = float(event.get("end_time") or start)
                x = 40 + (start - low) / span * usable
                w = max(3.0, (max(end, start) - start) / span * usable)
                color = SEVERITY_COLORS.get(str(event.get("severity", "")).lower(), QColor("#3b82c4"))
                rect = QRectF(x, mid - 13, max(3.0, w), 26)
                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(rect, 3, 3)
                self._markers.append((rect, event))
            painter.setPen(QColor("#555"))
            painter.drawText(4, int(mid) + 4, f"{low:.1f}s")
            painter.drawText(width - 44, int(mid) + 4, f"{high:.1f}s")
            painter.end()

        def mousePressEvent(self, event: Any) -> None:
            pos = event.position()
            for rect, item in self._markers:
                if rect.adjusted(-3, -3, 3, 3).contains(pos):
                    self.event_selected.emit(item)
                    QToolTip.showText(event.globalPosition().toPoint(), str(item.get("description", "")))
                    return
            super().mousePressEvent(event)
else:

    class TimelineWidget:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
