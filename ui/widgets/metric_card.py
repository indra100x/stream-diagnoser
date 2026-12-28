from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

    class MetricCard(QFrame):
        def __init__(self, title: str, value: str = "—", detail: str = "", parent: Any = None) -> None:
            super().__init__(parent)
            self.setObjectName("metricCard")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(12, 10, 12, 10)
            layout.setSpacing(2)
            self.title_label = QLabel(title)
            self.title_label.setObjectName("metricTitle")
            self.value_label = QLabel(value)
            self.value_label.setObjectName("metricValue")
            self.detail_label = QLabel(detail)
            self.detail_label.setObjectName("metricDetail")
            self.detail_label.setWordWrap(True)
            layout.addWidget(self.title_label)
            layout.addWidget(self.value_label)
            layout.addWidget(self.detail_label)

        def set_value(self, value: str, detail: str = "") -> None:
            self.value_label.setText(value)
            self.detail_label.setText(detail)
else:

    class MetricCard:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
