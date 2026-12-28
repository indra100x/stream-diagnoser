from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import QWidget

    class CategoryScoreChart(QWidget):
        """Simple Qt-native bar chart for real category scores (no fake values)."""

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setMinimumHeight(190)
            self._categories: list[tuple[str, float | None, float]] = []

        def set_health_report(self, report: dict[str, Any] | None) -> None:
            self._categories = []
            if report:
                for name, category in (report.get("category_scores") or {}).items():
                    self._categories.append(
                        (str(name), category.get("score"), float(category.get("coverage", 0.0)))
                    )
            self.update()

        def paintEvent(self, event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#f7f8fa"))
            if not self._categories:
                painter.setPen(QColor("#666"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No health category scores available")
                painter.end()
                return
            width = self.width()
            height = self.height()
            left, top, bottom = 150, 16, 24
            chart_width = max(40, width - left - 24)
            row_height = max(16.0, (height - top - bottom) / len(self._categories))
            for index, (name, score, coverage) in enumerate(self._categories):
                y = top + index * row_height
                painter.setPen(QColor("#333"))
                painter.drawText(8, int(y + row_height / 2 + 4), name[:22])
                bar = QRectF(left, y + 2, chart_width, max(6.0, row_height - 8))
                painter.setBrush(QColor("#e2e6eb"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(bar, 3, 3)
                if score is not None:
                    filled = QRectF(left, y + 2, chart_width * max(0.0, min(100.0, float(score))) / 100.0, bar.height())
                    color = QColor("#3a9b6c") if score >= 80 else QColor("#c98a1b") if score >= 55 else QColor("#d64545")
                    painter.setBrush(color)
                    painter.drawRoundedRect(filled, 3, 3)
                    label = f"{float(score):.0f} · cov {coverage * 100:.0f}%"
                else:
                    label = f"not scored · cov {coverage * 100:.0f}%"
                painter.setPen(QColor("#333"))
                painter.drawText(int(left + chart_width - 110), int(y + row_height / 2 + 4), label)
            painter.setPen(QPen(QColor("#c7ccd4"), 1))
            painter.end()
else:

    class CategoryScoreChart:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
