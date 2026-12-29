from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

    from ui.icons import icon
    from ui.theme import set_tone

    TONE_COLORS = {
        "good": "#059669",
        "warn": "#d97706",
        "bad": "#dc2626",
        "info": "#2563eb",
        "neutral": "#64748b",
    }

    class MetricCard(QFrame):
        def __init__(
            self,
            title: str,
            value: str = "—",
            detail: str = "",
            parent: Any = None,
            *,
            icon_name: str = "info",
            tone: str = "neutral",
        ) -> None:
            super().__init__(parent)
            self.setObjectName("metricCard")
            self._icon_name = icon_name
            layout = QHBoxLayout(self)
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(12)
            self.icon_label = QLabel()
            self.icon_label.setFixedSize(36, 36)
            self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(self.icon_label, 0)
            text_layout = QVBoxLayout()
            text_layout.setSpacing(1)
            self.title_label = QLabel(title.upper())
            self.title_label.setObjectName("metricTitle")
            self.value_label = QLabel(value)
            self.value_label.setObjectName("metricValue")
            self.detail_label = QLabel(detail)
            self.detail_label.setObjectName("metricDetail")
            self.detail_label.setWordWrap(True)
            text_layout.addWidget(self.title_label)
            text_layout.addWidget(self.value_label)
            text_layout.addWidget(self.detail_label)
            layout.addLayout(text_layout, 1)
            self._tone = "neutral"
            self.set_tone(tone)

        def set_tone(self, tone: str) -> None:
            self._tone = tone
            set_tone(self, tone)
            color = TONE_COLORS.get(tone, TONE_COLORS["neutral"])
            self.icon_label.setPixmap(icon(self._icon_name, color).pixmap(22, 22))

        def set_value(self, value: str, detail: str = "", *, tone: str | None = None) -> None:
            self.value_label.setText(value)
            self.detail_label.setText(detail)
            if tone is not None:
                self.set_tone(tone)
else:

    class MetricCard:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
