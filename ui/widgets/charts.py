from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
    from PySide6.QtWidgets import QWidget

    CATEGORY_LABELS = {
        "network_acquisition": "Network & acquisition",
        "transport_integrity": "Transport integrity",
        "timestamp_consistency": "Timestamps",
        "audio_integrity": "Audio",
        "video_integrity": "Video",
    }

    class CategoryScoreChart(QWidget):
        """Qt-native bar chart for real category scores and coverage."""

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setMinimumHeight(170)
            self._categories: list[tuple[str, float | None, float]] = []

        def set_health_report(self, report: dict[str, Any] | None) -> None:
            self._categories = []
            if report:
                for name, category in (report.get("category_scores") or {}).items():
                    score = category.get("score")
                    self._categories.append(
                        (
                            str(name),
                            None if score is None else float(score),
                            float(category.get("coverage", 0.0)),
                        )
                    )
            self.setMinimumHeight(max(170, min(230, 32 * len(self._categories) + 18)))
            self.update()

        def paintEvent(self, event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#ffffff"))
            if not self._categories:
                painter.setPen(QColor("#64748b"))
                painter.drawText(
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter,
                    "No category scores yet\nRun a diagnosis to see scored categories and coverage.",
                )
                painter.end()
                return

            width = float(self.width())
            height = float(self.height())
            left = 176.0
            right = 132.0
            top = 12.0
            bottom = 8.0
            chart_width = max(40.0, width - left - right)
            row_height = (height - top - bottom) / len(self._categories)
            bar_height = 11.0

            painter.setPen(QColor("#f1f5f9"))
            for fraction in (0.25, 0.5, 0.75):
                x = left + chart_width * fraction
                painter.drawLine(int(x), int(top), int(x), int(height - bottom))

            for index, (name, score, coverage) in enumerate(self._categories):
                y = top + index * row_height
                center = y + row_height / 2
                label = CATEGORY_LABELS.get(name, name.replace("_", " ").title())
                label_font = painter.font()
                label_font.setPointSizeF(9.5)
                label_font.setWeight(QFont.Weight.Medium)
                painter.setFont(label_font)
                painter.setPen(QColor("#334155"))
                metrics = QFontMetrics(label_font)
                elided = metrics.elidedText(label, Qt.TextElideMode.ElideRight, int(left - 20))
                painter.drawText(
                    QRectF(4, y, left - 16, row_height),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    elided,
                )

                track = QRectF(left, center - bar_height / 2, chart_width, bar_height)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#e2e8f0"))
                painter.drawRoundedRect(track, 5.5, 5.5)

                if score is None:
                    score_text = "Not scored"
                    score_color = QColor("#64748b")
                else:
                    filled_width = chart_width * max(0.0, min(100.0, score)) / 100.0
                    if filled_width > 0:
                        if score >= 80:
                            color = QColor("#10b981")
                        elif score >= 55:
                            color = QColor("#f59e0b")
                        else:
                            color = QColor("#ef4444")
                        painter.setBrush(color)
                        painter.drawRoundedRect(
                            QRectF(left, center - bar_height / 2, max(filled_width, 4.0), bar_height),
                            5.5,
                            5.5,
                        )
                    score_text = f"{score:.0f} / 100"
                    score_color = QColor("#0f172a")

                score_font = painter.font()
                score_font.setPointSizeF(10.0)
                score_font.setWeight(QFont.Weight.DemiBold)
                painter.setFont(score_font)
                painter.setPen(score_color)
                painter.drawText(
                    QRectF(left + chart_width + 12, y, right - 16, row_height / 2),
                    Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
                    score_text,
                )
                small_font = painter.font()
                small_font.setPointSizeF(8.0)
                small_font.setWeight(QFont.Weight.Normal)
                painter.setFont(small_font)
                painter.setPen(QColor("#64748b"))
                painter.drawText(
                    QRectF(left + chart_width + 12, center + 1, right - 16, row_height / 2),
                    Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                    f"coverage {coverage * 100:.0f}%",
                )
            painter.end()
else:

    class CategoryScoreChart:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
