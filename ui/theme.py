from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE

if QT_AVAILABLE:
    from PySide6.QtCore import QPointF, QRect, QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

STYLESHEET = """
QMainWindow { background: #f1f5f9; }
QWidget { color: #0f172a; font-family: "Inter", "Segoe UI", "Noto Sans", "DejaVu Sans"; font-size: 10pt; }
QWidget#appRoot, QWidget#page, QStackedWidget { background: transparent; border: none; }
QWidget#sidebar { background: #0f172a; border-right: 1px solid #1e293b; }
QLabel#brandTitle { color: #f8fafc; font-size: 13pt; font-weight: 700; }
QLabel#brandSubtitle { color: #94a3b8; font-size: 8pt; }
QLabel#sidebarSection { color: #64748b; font-size: 7.5pt; font-weight: 700; padding: 4px 20px; }
QLabel#sidebarFooter { color: #64748b; font-size: 8pt; }
QLabel#sidebarBadge { color: #86efac; background: #052e16; border: 1px solid #14532d; border-radius: 8px; padding: 5px 9px; font-size: 8pt; }
QLabel#brandMark { background: #2563eb; border-radius: 10px; }
QListWidget#navList { background: transparent; border: none; outline: 0; padding: 0; }
QListWidget#navList::item { color: #cbd5e1; padding: 10px 12px; margin: 2px 10px; border-radius: 8px; }
QListWidget#navList::item:hover { background: #1e293b; color: #f8fafc; }
QListWidget#navList::item:selected { background: #2563eb; color: #ffffff; font-weight: 600; }
QListWidget#navList::item:selected:active { background: #2563eb; }
QLabel#pageTitle { font-size: 20pt; font-weight: 700; color: #0f172a; }
QLabel#pageSubtitle { color: #64748b; font-size: 10pt; }
QLabel#sectionTitle { color: #0f172a; font-size: 12pt; font-weight: 600; }
QLabel#panelTitle { color: #0f172a; font-size: 11pt; font-weight: 600; }
QLabel#mutedText, QLabel#helperText { color: #64748b; font-size: 9pt; }
QLabel#eyebrow { color: #2563eb; font-size: 8pt; font-weight: 700; }
QFrame#heroCard { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffffff, stop:1 #eff6ff); border: 1px solid #bfdbfe; border-radius: 14px; }
QLabel#heroTitle { color: #0f172a; font-size: 21pt; font-weight: 700; }
QLabel#heroSubtitle { color: #475569; font-size: 10pt; }
QFrame#heroCard QCheckBox { color: #334155; }
QFrame#heroCard QCheckBox:disabled { color: #94a3b8; }
QFrame#panelCard { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; }
QFrame#toolbarCard { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; }
QFrame#metricCard { background: #ffffff; border: 1px solid #e2e8f0; border-top: 3px solid #cbd5e1; border-radius: 12px; }
QFrame#metricCard[tone="good"] { border-top-color: #10b981; }
QFrame#metricCard[tone="warn"] { border-top-color: #f59e0b; }
QFrame#metricCard[tone="bad"] { border-top-color: #ef4444; }
QFrame#metricCard[tone="info"] { border-top-color: #3b82f6; }
QLabel#metricTitle { color: #64748b; font-size: 8pt; font-weight: 700; }
QLabel#metricValue { color: #0f172a; font-size: 18pt; font-weight: 700; }
QLabel#metricDetail { color: #64748b; font-size: 8.5pt; }
QFrame#statusBar { background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; }
QFrame#errorBanner { background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; }
QLabel#errorText { color: #991b1b; font-size: 9pt; }
QLabel#pillBadge { background: #e2e8f0; color: #334155; border-radius: 10px; padding: 3px 9px; font-size: 8pt; font-weight: 600; }
QLabel#pillBadge[tone="good"] { background: #dcfce7; color: #166534; }
QLabel#pillBadge[tone="warn"] { background: #fef3c7; color: #92400e; }
QLabel#pillBadge[tone="bad"] { background: #fee2e2; color: #991b1b; }
QLabel#pillBadge[tone="info"] { background: #dbeafe; color: #1e40af; }
QLabel#stepLabel { color: #64748b; font-size: 9pt; }
QLabel#stepLabel[tone="good"] { color: #475569; }
QLabel#stepLabel[tone="info"] { color: #1d4ed8; font-weight: 600; }
QLabel#stepLabel[tone="warn"] { color: #92400e; }
QLabel#stepLabel[tone="bad"] { color: #991b1b; font-weight: 600; }
QLabel#stepStatus { background: #f1f5f9; color: #64748b; border-radius: 9px; padding: 2px 7px; font-size: 7.5pt; font-weight: 600; }
QLabel#stepStatus[tone="good"] { background: #dcfce7; color: #166534; }
QLabel#stepStatus[tone="warn"] { background: #fef3c7; color: #92400e; }
QLabel#stepStatus[tone="bad"] { background: #fee2e2; color: #991b1b; }
QLabel#stepStatus[tone="info"] { background: #dbeafe; color: #1e40af; }
QLabel#successText { color: #166534; font-size: 9pt; font-weight: 600; }
QLabel#findingCode { color: #0f172a; font-size: 9.5pt; font-weight: 600; }
QLabel#findingHypothesis { color: #475569; font-size: 9pt; }
QPushButton { background: #ffffff; color: #1e293b; border: 1px solid #cbd5e1; border-radius: 8px; padding: 7px 14px; font-weight: 500; }
QPushButton:hover { background: #f8fafc; border-color: #94a3b8; }
QPushButton:pressed { background: #e2e8f0; }
QPushButton:disabled { background: #f8fafc; color: #94a3b8; border-color: #e2e8f0; }
QPushButton[variant="primary"] { background: #2563eb; color: #ffffff; border-color: #2563eb; font-weight: 600; }
QPushButton[variant="primary"]:hover { background: #1d4ed8; border-color: #1d4ed8; }
QPushButton[variant="primary"]:pressed { background: #1e40af; }
QPushButton[variant="primary"]:disabled { background: #e2e8f0; border-color: #e2e8f0; color: #94a3b8; }
QPushButton[variant="danger"] { color: #b91c1c; border-color: #fecaca; background: #ffffff; }
QPushButton[variant="danger"]:hover { background: #fef2f2; border-color: #fca5a5; }
QPushButton[variant="ghost"] { background: transparent; border: 1px solid transparent; color: #475569; }
QPushButton[variant="ghost"]:hover { background: #f1f5f9; color: #0f172a; }
QPushButton[size="large"] { padding: 10px 20px; font-size: 10.5pt; }
QPushButton#linkButton { background: transparent; border: none; color: #2563eb; padding: 4px 0; font-weight: 600; text-align: left; }
QPushButton#linkButton:hover { color: #1d4ed8; }
QPushButton#linkButton:disabled { color: #94a3b8; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextBrowser, QListWidget, QTableWidget {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 7px 9px;
    selection-background-color: #bfdbfe; selection-color: #0f172a;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus { border: 1px solid #2563eb; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QPlainTextEdit:disabled { background: #f8fafc; color: #64748b; }
QLineEdit#sourceEdit { padding: 10px 12px; font-size: 10.5pt; }
QComboBox { padding-right: 24px; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: #ffffff; border: 1px solid #e2e8f0; selection-background-color: #dbeafe; selection-color: #1e3a8a; }
QCheckBox { spacing: 8px; color: #334155; }
QCheckBox:hover { color: #0f172a; }
QCheckBox:disabled { color: #94a3b8; }
QTextBrowser { padding: 8px; }
QTextBrowser#plainBrowser { border: none; padding: 0; background: transparent; }
QScrollArea#pageScroll { background: transparent; border: none; }
QScrollArea#pageScroll > QWidget > QWidget { background: transparent; }
QTabWidget::pane { border: 1px solid #e2e8f0; border-radius: 10px; background: #ffffff; top: -1px; }
QTabBar::tab { background: transparent; color: #64748b; padding: 10px 16px; margin-right: 4px; border-bottom: 2px solid transparent; font-weight: 500; }
QTabBar::tab:selected { color: #2563eb; border-bottom: 2px solid #2563eb; font-weight: 600; }
QTabBar::tab:hover { color: #0f172a; }
QTableWidget { border: 1px solid #e2e8f0; border-radius: 8px; gridline-color: transparent; alternate-background-color: #f8fafc; padding: 0; }
QTableWidget::item { padding: 6px 8px; border-bottom: 1px solid #f1f5f9; }
QTableWidget::item:selected { background: #dbeafe; color: #1e3a8a; }
QHeaderView::section { background: #f8fafc; color: #64748b; padding: 8px 10px; border: none; border-bottom: 1px solid #e2e8f0; font-weight: 600; font-size: 8.5pt; }
QTableCornerButton::section { background: #f8fafc; border: none; }
QListWidget { border: 1px solid #e2e8f0; border-radius: 10px; padding: 4px; outline: 0; }
QListWidget::item { padding: 8px; border-radius: 6px; }
QListWidget::item:hover { background: #f8fafc; }
QListWidget::item:selected { background: #eff6ff; color: #1d4ed8; }
QListWidget#findingsList { border: none; padding: 0; background: transparent; }
QListWidget#findingsList::item { padding: 0; margin: 2px; border-radius: 8px; }
QListWidget#findingsList::item:selected { background: #eff6ff; }
QListWidget#lessonList { border: 1px solid #e2e8f0; padding: 4px; }
QListWidget#lessonList::item { padding: 8px 10px; }
QProgressBar { height: 8px; border: none; border-radius: 4px; background: #e2e8f0; color: transparent; }
QProgressBar::chunk { background: #2563eb; border-radius: 4px; }
QProgressBar#progressLarge { height: 10px; border-radius: 5px; }
QSplitter::handle { background: transparent; }
QSplitter::handle:horizontal { width: 8px; }
QSplitter::handle:vertical { height: 8px; }
QMenuBar { background: #ffffff; border-bottom: 1px solid #e2e8f0; padding: 2px 6px; }
QMenuBar::item { padding: 4px 10px; border-radius: 6px; background: transparent; }
QMenuBar::item:selected { background: #eff6ff; color: #1d4ed8; }
QMenu { background: #ffffff; border: 1px solid #e2e8f0; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: #eff6ff; color: #1d4ed8; }
QStatusBar { background: #ffffff; color: #64748b; border-top: 1px solid #e2e8f0; }
QStatusBar::item { border: none; }
QToolTip { background: #0f172a; color: #f8fafc; border: none; padding: 4px 8px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #cbd5e1; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #94a3b8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #cbd5e1; border-radius: 4px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: #94a3b8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
"""



if QT_AVAILABLE:

    class AppStyle(QProxyStyle):
        """Proxy style with consistent custom checkbox indicators on every platform."""

        INDICATOR_SIZE = 18

        def drawPrimitive(self, element: Any, option: Any, painter: QPainter, widget: Any = None) -> None:
            if element == QStyle.PrimitiveElement.PE_IndicatorCheckBox:
                self._draw_checkbox(option, painter)
                return
            super().drawPrimitive(element, option, painter, widget)

        def subElementRect(self, element: Any, option: Any, widget: Any = None) -> QRect:
            if element == QStyle.SubElement.SE_CheckBoxIndicator:
                rect = option.rect
                size = self.INDICATOR_SIZE
                if 0 < rect.height() < size:
                    size = rect.height()
                y = rect.y() + max(0, (rect.height() - size) // 2)
                return QRect(rect.x(), y, size, size)
            return super().subElementRect(element, option, widget)

        def sizeFromContents(
            self,
            contents_type: Any,
            option: Any,
            size: Any,
            widget: Any = None,
        ) -> Any:
            result = super().sizeFromContents(contents_type, option, size, widget)
            if contents_type == QStyle.ContentsType.CT_CheckBox:
                result.setHeight(max(result.height(), 24))
                result.setWidth(result.width() + 4)
            return result

        def _draw_checkbox(self, option: Any, painter: QPainter) -> None:
            rect = option.rect
            size = self.INDICATOR_SIZE
            if rect.width() > size + 6 or rect.height() > size + 6:
                rect = QRect(
                    rect.x(),
                    rect.y() + max(0, (rect.height() - size) // 2),
                    size,
                    size,
                )
            enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
            hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
            checked = bool(option.state & QStyle.StateFlag.State_On)
            partial = bool(option.state & QStyle.StateFlag.State_NoChange)

            if checked or partial:
                fill = QColor("#2563eb") if enabled else QColor("#93c5fd")
                if hovered and enabled:
                    fill = QColor("#1d4ed8")
                border = fill
            else:
                fill = QColor("#ffffff") if enabled else QColor("#f8fafc")
                border = QColor("#94a3b8") if hovered and enabled else QColor("#cbd5e1")
                if not enabled:
                    border = QColor("#e2e8f0")

            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            box = QRectF(rect).adjusted(0.8, 0.8, -0.8, -0.8)
            painter.setPen(QPen(border, 1.6))
            painter.setBrush(fill)
            painter.drawRoundedRect(box, 4.5, 4.5)

            if checked:
                pen = QPen(
                    QColor("#ffffff"),
                    2.2,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                x = float(rect.x())
                y = float(rect.y())
                w = float(rect.width())
                h = float(rect.height())
                path = QPainterPath()
                path.moveTo(QPointF(x + w * 0.25, y + h * 0.52))
                path.lineTo(QPointF(x + w * 0.42, y + h * 0.69))
                path.lineTo(QPointF(x + w * 0.75, y + h * 0.33))
                painter.drawPath(path)
            elif partial:
                painter.setPen(
                    QPen(
                        QColor("#ffffff"),
                        2.2,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                    )
                )
                x = float(rect.x())
                y = float(rect.y())
                w = float(rect.width())
                h = float(rect.height())
                painter.drawLine(
                    QPointF(x + w * 0.28, y + h * 0.5),
                    QPointF(x + w * 0.72, y + h * 0.5),
                )

            if enabled and option.state & QStyle.StateFlag.State_HasFocus:
                painter.setPen(QPen(QColor("#93c5fd"), 1.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(QRectF(rect).adjusted(1.6, 1.6, -1.6, -1.6), 3.4, 3.4)
            painter.restore()

    def ensure_app_style() -> None:
        app = QApplication.instance()
        if app is None or isinstance(app.style(), AppStyle):
            return
        app.setStyle(AppStyle())

else:

    def ensure_app_style() -> None:
        return


def set_tone(widget: Any, tone: str) -> None:
    if not QT_AVAILABLE:
        return
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def score_tone(score: float | None) -> str:
    if score is None:
        return "neutral"
    if score >= 80:
        return "good"
    if score >= 55:
        return "warn"
    return "bad"


def coverage_tone(coverage: float | None) -> str:
    if coverage is None:
        return "neutral"
    if coverage >= 0.8:
        return "good"
    if coverage >= 0.5:
        return "warn"
    return "bad"
