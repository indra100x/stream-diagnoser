from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

    def _draw_glyph(painter: Any, name: str) -> None:
        if name == "dashboard":
            for x, y in ((12, 12), (36, 12), (12, 36), (36, 36)):
                painter.drawRoundedRect(QRectF(x - 6, y - 6, 16, 16), 3, 3)
        elif name == "analysis":
            painter.drawLine(QPointF(12, 50), QPointF(12, 34))
            painter.drawLine(QPointF(26, 50), QPointF(26, 20))
            painter.drawLine(QPointF(40, 50), QPointF(40, 28))
            painter.drawLine(QPointF(54, 50), QPointF(54, 12))
        elif name == "compare":
            painter.drawLine(QPointF(10, 22), QPointF(50, 22))
            painter.drawLine(QPointF(42, 14), QPointF(50, 22))
            painter.drawLine(QPointF(50, 42), QPointF(10, 42))
            painter.drawLine(QPointF(18, 34), QPointF(10, 42))
        elif name == "learn":
            path = QPainterPath()
            path.moveTo(32, 16)
            path.cubicTo(24, 10, 12, 10, 8, 14)
            path.lineTo(8, 46)
            path.cubicTo(14, 42, 24, 42, 32, 48)
            path.cubicTo(40, 42, 50, 42, 56, 46)
            path.lineTo(56, 14)
            path.cubicTo(52, 10, 40, 10, 32, 16)
            path.moveTo(32, 16)
            path.lineTo(32, 48)
            painter.drawPath(path)
        elif name == "history":
            painter.drawEllipse(QPointF(32, 32), 20, 20)
            painter.drawLine(QPointF(32, 20), QPointF(32, 33))
            painter.drawLine(QPointF(32, 33), QPointF(42, 39))
        elif name == "settings":
            painter.drawEllipse(QPointF(32, 32), 9, 9)
            painter.drawEllipse(QPointF(32, 32), 20, 20)
            for angle_point in (
                (32, 8), (32, 56), (8, 32), (56, 32),
                (15, 15), (49, 15), (15, 49), (49, 49),
            ):
                painter.drawLine(QPointF(32, 32), QPointF(*angle_point))
        elif name == "stream":
            painter.drawLine(QPointF(8, 32), QPointF(16, 32))
            painter.drawLine(QPointF(16, 32), QPointF(22, 18))
            painter.drawLine(QPointF(22, 18), QPointF(30, 46))
            painter.drawLine(QPointF(30, 46), QPointF(38, 24))
            painter.drawLine(QPointF(38, 24), QPointF(44, 32))
            painter.drawLine(QPointF(44, 32), QPointF(56, 32))
        elif name == "play":
            path = QPainterPath()
            path.moveTo(20, 12)
            path.lineTo(50, 32)
            path.lineTo(20, 52)
            path.closeSubpath()
            painter.drawPath(path)
        elif name == "stop":
            painter.drawRoundedRect(QRectF(16, 16, 32, 32), 5, 5)
        elif name == "folder":
            path = QPainterPath()
            path.moveTo(8, 18)
            path.lineTo(26, 18)
            path.lineTo(32, 24)
            path.lineTo(56, 24)
            path.lineTo(56, 48)
            path.lineTo(8, 48)
            path.closeSubpath()
            painter.drawPath(path)
        elif name == "refresh":
            painter.drawArc(QRectF(12, 12, 40, 40), 40 * 16, 280 * 16)
            painter.drawLine(QPointF(44, 12), QPointF(52, 18))
            painter.drawLine(QPointF(52, 18), QPointF(46, 26))
        elif name == "save":
            painter.drawLine(QPointF(32, 10), QPointF(32, 40))
            painter.drawLine(QPointF(22, 30), QPointF(32, 40))
            painter.drawLine(QPointF(42, 30), QPointF(32, 40))
            painter.drawLine(QPointF(12, 44), QPointF(12, 54))
            painter.drawLine(QPointF(12, 54), QPointF(52, 54))
            painter.drawLine(QPointF(52, 54), QPointF(52, 44))
        elif name == "trash":
            painter.drawLine(QPointF(12, 18), QPointF(52, 18))
            painter.drawLine(QPointF(24, 18), QPointF(26, 10))
            painter.drawLine(QPointF(26, 10), QPointF(38, 10))
            painter.drawLine(QPointF(38, 10), QPointF(40, 18))
            painter.drawRoundedRect(QRectF(16, 18, 32, 36), 3, 3)
            painter.drawLine(QPointF(26, 28), QPointF(26, 44))
            painter.drawLine(QPointF(38, 28), QPointF(38, 44))
        elif name == "open":
            painter.drawLine(QPointF(30, 36), QPointF(52, 14))
            painter.drawLine(QPointF(38, 14), QPointF(52, 14))
            painter.drawLine(QPointF(52, 14), QPointF(52, 28))
            painter.drawLine(QPointF(28, 20), QPointF(12, 20))
            painter.drawLine(QPointF(12, 20), QPointF(12, 52))
            painter.drawLine(QPointF(12, 52), QPointF(44, 52))
            painter.drawLine(QPointF(44, 52), QPointF(44, 36))
        elif name == "search":
            painter.drawEllipse(QPointF(27, 27), 15, 15)
            painter.drawLine(QPointF(38, 38), QPointF(54, 54))
        elif name == "check":
            painter.drawLine(QPointF(12, 34), QPointF(26, 48))
            painter.drawLine(QPointF(26, 48), QPointF(52, 16))
        elif name == "book":
            painter.drawRoundedRect(QRectF(12, 10, 40, 44), 4, 4)
            painter.drawLine(QPointF(32, 10), QPointF(32, 54))
            painter.drawLine(QPointF(20, 24), QPointF(26, 24))
            painter.drawLine(QPointF(38, 24), QPointF(44, 24))
            painter.drawLine(QPointF(20, 34), QPointF(26, 34))
            painter.drawLine(QPointF(38, 34), QPointF(44, 34))
        elif name == "shield":
            path = QPainterPath()
            path.moveTo(32, 8)
            path.lineTo(52, 16)
            path.lineTo(52, 32)
            path.cubicTo(52, 44, 42, 52, 32, 56)
            path.cubicTo(22, 52, 12, 44, 12, 32)
            path.lineTo(12, 16)
            path.closeSubpath()
            painter.drawPath(path)
        elif name == "coverage":
            painter.drawEllipse(QPointF(32, 32), 22, 22)
            painter.drawLine(QPointF(32, 32), QPointF(32, 10))
            painter.drawLine(QPointF(32, 32), QPointF(48, 42))
        elif name == "list":
            for y in (16, 32, 48):
                painter.drawEllipse(QPointF(12, y), 3, 3)
                painter.drawLine(QPointF(22, y), QPointF(54, y))
        elif name == "target":
            painter.drawEllipse(QPointF(32, 32), 22, 22)
            painter.drawEllipse(QPointF(32, 32), 12, 12)
            painter.drawEllipse(QPointF(32, 32), 3, 3)
        elif name == "swap":
            painter.drawLine(QPointF(10, 22), QPointF(52, 22))
            painter.drawLine(QPointF(42, 12), QPointF(52, 22))
            painter.drawLine(QPointF(52, 22), QPointF(42, 32))
            painter.drawLine(QPointF(54, 42), QPointF(12, 42))
            painter.drawLine(QPointF(22, 32), QPointF(12, 42))
            painter.drawLine(QPointF(12, 42), QPointF(22, 52))
        elif name == "reset":
            painter.drawArc(QRectF(14, 14, 36, 36), 30 * 16, 300 * 16)
            painter.drawLine(QPointF(14, 24), QPointF(20, 12))
            painter.drawLine(QPointF(14, 24), QPointF(26, 22))
        elif name == "info":
            painter.drawEllipse(QPointF(32, 32), 22, 22)
            painter.drawLine(QPointF(32, 28), QPointF(32, 44))
            painter.drawEllipse(QPointF(32, 20), 2, 2)
        elif name == "lock":
            painter.drawRoundedRect(QRectF(14, 28, 36, 26), 5, 5)
            painter.drawArc(QRectF(21, 10, 22, 30), 0, 180 * 16)
        elif name == "clock":
            painter.drawEllipse(QPointF(32, 32), 22, 22)
            painter.drawLine(QPointF(32, 18), QPointF(32, 32))
            painter.drawLine(QPointF(32, 32), QPointF(44, 38))

    def icon(name: str, color: str = "#64748b") -> QIcon:
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(
            QColor(color),
            4.2,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        _draw_glyph(painter, name)
        painter.end()
        return QIcon(pixmap)

    def app_icon() -> QIcon:
        pixmap = QPixmap(128, 128)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2563eb"))
        painter.drawRoundedRect(QRectF(4, 4, 120, 120), 28, 28)
        pen = QPen(
            QColor("#ffffff"),
            8,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(QPointF(22, 66), QPointF(36, 66))
        painter.drawLine(QPointF(36, 66), QPointF(46, 38))
        painter.drawLine(QPointF(46, 38), QPointF(60, 90))
        painter.drawLine(QPointF(60, 90), QPointF(74, 48))
        painter.drawLine(QPointF(74, 48), QPointF(86, 66))
        painter.drawLine(QPointF(86, 66), QPointF(106, 66))
        painter.end()
        return QIcon(pixmap)
else:

    def _unavailable(*_args: Any, **_kwargs: Any) -> Any:
        raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR

    icon = _unavailable
    app_icon = _unavailable
