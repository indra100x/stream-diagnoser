from __future__ import annotations

import html
from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QHBoxLayout,
        QLabel,
        QProgressBar,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from ui.widgets.metric_card import MetricCard
    from ui.widgets.stream_input import StreamInputWidget

    class DashboardPage(QWidget):
        start_requested = Signal()
        stop_requested = Signal()

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            layout = QVBoxLayout(self)
            title = QLabel("Stream Diagnoser")
            title.setObjectName("pageTitle")
            layout.addWidget(title)
            subtitle = QLabel(
                "Inspect saved captures or authorized streams. Facts and hypotheses are kept separate; "
                "missing checks are never counted as passed."
            )
            subtitle.setWordWrap(True)
            layout.addWidget(subtitle)
            self.stream_input = StreamInputWidget()
            self.stream_input.start_requested.connect(self.start_requested.emit)
            self.stream_input.stop_requested.connect(self.stop_requested.emit)
            layout.addWidget(self.stream_input)
            controls = QHBoxLayout()
            self.progress = QProgressBar()
            self.progress.setRange(0, 0)
            self.progress.setVisible(False)
            self.status_label = QLabel("Ready. Local network URLs are blocked unless explicitly enabled.")
            self.status_label.setWordWrap(True)
            controls.addWidget(self.status_label, 1)
            controls.addWidget(self.progress)
            layout.addLayout(controls)
            cards = QHBoxLayout()
            self.health_card = MetricCard("Health", "—", "No diagnosis yet")
            self.coverage_card = MetricCard("Coverage", "—", "No checks analyzed")
            self.observation_card = MetricCard("Observations", "0", "Direct facts")
            self.finding_card = MetricCard("Hypotheses", "0", "Evidence-backed findings")
            for card in (self.health_card, self.coverage_card, self.observation_card, self.finding_card):
                cards.addWidget(card)
            layout.addLayout(cards)
            layout.addWidget(QLabel("Latest findings"))
            self.findings_summary = QTextBrowser()
            self.findings_summary.setHtml("<p>No analysis has run in this session.</p>")
            layout.addWidget(self.findings_summary, 1)

        def set_running(self, running: bool) -> None:
            self.stream_input.set_running(running)
            self.progress.setVisible(running)
            if not running:
                self.status_label.setText("Ready.")

        def set_status(self, text: str) -> None:
            self.status_label.setText(text)

        def set_source(self, source: str) -> None:
            self.stream_input.set_source(source)
            self.status_label.setText("Capture selected. Choose Start diagnosis to analyze it.")

        def show_session(self, session: Any) -> None:
            data = session.to_dict() if hasattr(session, "to_dict") else dict(session)
            health = data.get("health_report")
            if health and health.get("overall_score") is not None:
                provisional = " (provisional)" if health.get("provisional") else ""
                self.health_card.set_value(
                    f"{float(health['overall_score']):.1f} / 100",
                    f"{health.get('band')}{provisional}",
                )
                self.coverage_card.set_value(
                    f"{float(health.get('coverage', 0.0)) * 100:.0f}%",
                    f"{len(data.get('checks_not_analyzed', {}))} check(s) not analyzed",
                )
            else:
                self.health_card.set_value("Unknown", "Not enough checks completed")
                self.coverage_card.set_value("Unknown", "Not analyzed")
            events = data.get("events", [])
            observations = [e for e in events if e.get("nature") == "observation"]
            findings = data.get("findings", [])
            self.observation_card.set_value(str(len(observations)), "Recorded facts/measurements")
            self.finding_card.set_value(str(len(findings)), "Hypotheses, not facts")
            if findings:
                rows = "".join(
                    f"<li><b>{html.escape(str(item.get('hypothesis_code')))}</b> "
                    f"[{html.escape(str(item.get('confidence_band') or 'unknown'))}]: "
                    f"{html.escape(str(item.get('hypothesis', '')))}</li>"
                    for item in findings
                )
                self.findings_summary.setHtml(f"<ul>{rows}</ul>")
            else:
                self.findings_summary.setHtml(
                    "<p>No root-cause finding was produced. Open Detailed analysis to inspect observations "
                    "and checks that were not analyzed.</p>"
                )
            self.status_label.setText(f"Session {data.get('session_id')} — {data.get('state')}")
else:

    class DashboardPage:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
