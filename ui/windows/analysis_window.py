from __future__ import annotations

from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import (
        QHBoxLayout,
        QLabel,
        QListWidget,
        QPushButton,
        QSplitter,
        QTabWidget,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from ui.widgets.charts import CategoryScoreChart
    from ui.widgets.event_table import EventTableWidget
    from ui.widgets.metric_card import MetricCard
    from ui.widgets.timeline import TimelineWidget

    class AnalysisWindow(QWidget):
        finding_explain_requested = Signal(object, object)
        event_explain_requested = Signal(object)

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self._session_data: dict[str, Any] = {}
            self._events: list[dict[str, Any]] = []
            self._findings: list[dict[str, Any]] = []
            root = QVBoxLayout(self)
            self.title_label = QLabel("Detailed analysis")
            self.title_label.setObjectName("pageTitle")
            self.summary_label = QLabel("Start a diagnosis to inspect evidence, events, and findings.")
            self.summary_label.setWordWrap(True)
            root.addWidget(self.title_label)
            root.addWidget(self.summary_label)

            cards = QHBoxLayout()
            self.health_card = MetricCard("Health", "—", "No complete checks")
            self.coverage_card = MetricCard("Coverage", "—", "Not analyzed")
            self.observation_card = MetricCard("Observations", "0", "Recorded facts")
            self.finding_card = MetricCard("Findings", "0", "Hypotheses only")
            for card in (self.health_card, self.coverage_card, self.observation_card, self.finding_card):
                cards.addWidget(card)
            root.addLayout(cards)

            tabs = QTabWidget()
            overview = QWidget()
            overview_layout = QVBoxLayout(overview)
            overview_layout.addWidget(QLabel("Health categories (missing checks lower coverage and are not passed)"))
            self.chart = CategoryScoreChart()
            overview_layout.addWidget(self.chart)
            overview_layout.addWidget(QLabel("Event timeline (double-click or select an event for details)"))
            self.timeline = TimelineWidget()
            self.timeline.event_selected.connect(self._show_event_detail)
            overview_layout.addWidget(self.timeline)
            self.detail_browser = QTextBrowser()
            self.detail_browser.setMaximumHeight(190)
            overview_layout.addWidget(self.detail_browser)
            tabs.addTab(overview, "Overview & timeline")

            events_tab = QWidget()
            events_layout = QVBoxLayout(events_tab)
            self.event_table = EventTableWidget()
            self.event_table.event_selected.connect(self._show_event_detail)
            events_layout.addWidget(self.event_table)
            explain_event_button = QPushButton("Explain selected event")
            explain_event_button.clicked.connect(self._explain_selected_event)
            events_layout.addWidget(explain_event_button)
            tabs.addTab(events_tab, "Events")

            findings_tab = QWidget()
            findings_layout = QVBoxLayout(findings_tab)
            splitter = QSplitter()
            self.findings_list = QListWidget()
            self.findings_list.currentRowChanged.connect(self._show_finding_detail)
            self.findings_list.itemDoubleClicked.connect(lambda _: self._explain_current_finding())
            self.finding_browser = QTextBrowser()
            splitter.addWidget(self.findings_list)
            splitter.addWidget(self.finding_browser)
            splitter.setStretchFactor(1, 1)
            findings_layout.addWidget(splitter, 1)
            self.explain_finding_button = QPushButton("Explain selected finding")
            self.explain_finding_button.clicked.connect(self._explain_current_finding)
            findings_layout.addWidget(self.explain_finding_button)
            tabs.addTab(findings_tab, "Root-cause hypotheses")
            root.addWidget(tabs, 1)

        def set_session(self, session: Any) -> None:
            data = session.to_dict() if hasattr(session, "to_dict") else dict(session)
            self._session_data = data
            self._events = list(data.get("events", []))
            self._findings = list(data.get("findings", []))
            health = data.get("health_report")
            summary = {
                "score": health.get("overall_score") if health else None,
                "band": health.get("band") if health else None,
                "provisional": health.get("provisional", False) if health else False,
                "coverage": health.get("coverage") if health else None,
            }
            if summary["score"] is None:
                self.health_card.set_value("Unknown", "Not enough checks completed")
            else:
                provisional = " (provisional)" if summary["provisional"] else ""
                self.health_card.set_value(
                    f"{float(summary['score']):.1f} / 100",
                    f"{summary['band']}{provisional}",
                )
            coverage = summary["coverage"]
            self.coverage_card.set_value(
                "Unknown" if coverage is None else f"{float(coverage) * 100:.0f}%",
                f"{len(data.get('checks_not_analyzed', {}))} check(s) not analyzed"
                if data.get("checks_not_analyzed")
                else "All configured checks analyzed",
            )
            observations = [e for e in self._events if e.get("nature") == "observation"]
            self.observation_card.set_value(str(len(observations)), "Recorded facts/measurements")
            self.finding_card.set_value(str(len(self._findings)), "Hypotheses requiring evidence")
            stream = data.get("stream", {})
            self.summary_label.setText(
                f"Session {data.get('session_id')} · {data.get('state')} · "
                f"{stream.get('display_name') or stream.get('source', '')}"
            )
            self.chart.set_health_report(health)
            self.event_table.set_events(self._events)
            self.timeline.set_events(self._events)
            self.findings_list.clear()
            for finding in self._findings:
                band = finding.get("confidence_band") or "unknown"
                self.findings_list.addItem(
                    f"[{band}] {finding.get('hypothesis_code')}: {finding.get('hypothesis', '')[:80]}"
                )
            if not self._findings:
                self.finding_browser.setHtml("<p>No root-cause finding was produced. Inspect observations and missing checks.</p>")
            elif self.findings_list.count():
                self.findings_list.setCurrentRow(0)
            self.detail_browser.setHtml("<p>Select an event on the timeline or in the Events tab.</p>")

        def clear_session(self) -> None:
            self._session_data = {}
            self._events = []
            self._findings = []
            self.chart.set_health_report(None)
            self.event_table.set_events([])
            self.timeline.set_events([])
            self.findings_list.clear()
            self.finding_browser.clear()

        def _show_event_detail(self, event: dict[str, Any]) -> None:
            evidence = event.get("evidence") or {}
            rows = "".join(
                f"<tr><td><code>{key}</code></td><td>{value}</td></tr>" for key, value in evidence.items()
            )
            self.detail_browser.setHtml(
                f"<h3>{event.get('code')}</h3><p>{event.get('description', '')}</p>"
                f"<p>Severity: {event.get('severity')} · Nature: {event.get('nature')} · "
                f"PID: {event.get('pid') if event.get('pid') is not None else '—'} · "
                f"Track: {event.get('track') or '—'}</p>"
                f"<p>Event ID: <code>{event.get('event_id')}</code></p>"
                + (f"<table>{rows}</table>" if rows else "<p>No structured evidence recorded.</p>")
            )

        def _explain_selected_event(self) -> None:
            rows = {index.row() for index in self.event_table.table.selectedIndexes()}
            if len(rows) != 1:
                return
            row = rows.pop()
            item = self.event_table.table.item(row, 7)
            if item is None:
                return
            for event in self._events:
                if event.get("event_id") == item.text():
                    self.event_explain_requested.emit(event)
                    return

        def _show_finding_detail(self, row: int) -> None:
            if row < 0 or row >= len(self._findings):
                return
            finding = self._findings[row]
            evidence = "".join(f"<li>{item}</li>" for item in finding.get("supporting_evidence", []))
            missing = "".join(f"<li>{item}</li>" for item in finding.get("missing_evidence", []))
            self.finding_browser.setHtml(
                f"<h3>{finding.get('hypothesis_code')}</h3><p>{finding.get('hypothesis', '')}</p>"
                f"<p><b>Confidence:</b> {finding.get('confidence_band')} "
                f"({float(finding.get('confidence', 0.0)) * 100:.0f}%) · "
                f"<b>Fault domain:</b> {finding.get('fault_domain')}</p>"
                f"<p><b>Supporting evidence:</b></p><ul>{evidence or '<li>See linked observation IDs.</li>'}</ul>"
                f"<p><b>Still missing:</b></p><ul>{missing or '<li>None recorded</li>'}</ul>"
                f"<p><b>Suggested next test:</b> {finding.get('suggested_next_test') or 'None'}</p>"
            )

        def _explain_current_finding(self) -> None:
            row = self.findings_list.currentRow()
            if 0 <= row < len(self._findings):
                self.finding_explain_requested.emit(self._findings[row], list(self._events))
else:

    class AnalysisWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
