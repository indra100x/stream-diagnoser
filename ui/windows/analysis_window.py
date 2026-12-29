from __future__ import annotations

from typing import Any

from ui.html import badge, bullet_list, esc, kv_table, styled_html
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QSize, Qt, Signal
    from PySide6.QtWidgets import (
        QFrame,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QPushButton,
        QScrollArea,
        QSplitter,
        QTabWidget,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from ui.icons import icon
    from ui.theme import coverage_tone, score_tone, set_tone
    from ui.widgets.charts import CategoryScoreChart
    from ui.widgets.event_table import EventTableWidget
    from ui.widgets.metric_card import MetricCard
    from ui.widgets.timeline import TimelineWidget

    class FindingItemWidget(QFrame):
        def __init__(self, finding: dict[str, Any], parent: Any = None) -> None:
            super().__init__(parent)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(10, 8, 10, 8)
            layout.setSpacing(3)
            top = QHBoxLayout()
            top.setSpacing(6)
            code = QLabel(str(finding.get("hypothesis_code") or "Finding"))
            code.setObjectName("findingCode")
            top.addWidget(code, 1)
            band = str(finding.get("confidence_band") or "unknown").lower()
            tone = {"high": "good", "medium": "warn", "low": "bad"}.get(band, "neutral")
            confidence = QLabel(band.upper())
            confidence.setObjectName("pillBadge")
            set_tone(confidence, tone)
            top.addWidget(confidence)
            layout.addLayout(top)
            hypothesis = QLabel(str(finding.get("hypothesis") or ""))
            hypothesis.setObjectName("findingHypothesis")
            hypothesis.setWordWrap(True)
            layout.addWidget(hypothesis)

    class AnalysisWindow(QWidget):
        finding_explain_requested = Signal(object, object)
        event_explain_requested = Signal(object)
        export_requested = Signal(str)

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setObjectName("page")
            self._session_data: dict[str, Any] = {}
            self._events: list[dict[str, Any]] = []
            self._findings: list[dict[str, Any]] = []
            self._selected_event: dict[str, Any] | None = None
            self._selected_finding_index: int | None = None
            root = QVBoxLayout(self)
            root.setContentsMargins(28, 22, 28, 22)
            root.setSpacing(12)

            header = QHBoxLayout()
            header.setSpacing(12)
            header_text = QVBoxLayout()
            header_text.setSpacing(2)
            self.title_label = QLabel("Detailed analysis")
            self.title_label.setObjectName("pageTitle")
            self.summary_label = QLabel("Start a diagnosis to inspect evidence, events, and findings.")
            self.summary_label.setObjectName("pageSubtitle")
            self.summary_label.setWordWrap(True)
            header_text.addWidget(self.title_label)
            header_text.addWidget(self.summary_label)
            header.addLayout(header_text, 1)
            self.export_json_button = QPushButton("Export JSON")
            self.export_json_button.setIcon(icon("save"))
            self.export_json_button.setEnabled(False)
            self.export_json_button.clicked.connect(lambda: self.export_requested.emit("json"))
            self.export_html_button = QPushButton("Export HTML")
            self.export_html_button.setIcon(icon("save"))
            self.export_html_button.setEnabled(False)
            self.export_html_button.clicked.connect(lambda: self.export_requested.emit("html"))
            header.addWidget(self.export_json_button)
            header.addWidget(self.export_html_button)
            root.addLayout(header)

            cards = QHBoxLayout()
            cards.setSpacing(12)
            self.health_card = MetricCard("Health", "—", "No complete checks", icon_name="shield")
            self.coverage_card = MetricCard("Coverage", "—", "Not analyzed", icon_name="coverage")
            self.observation_card = MetricCard("Observations", "0", "Recorded facts", icon_name="list")
            self.finding_card = MetricCard("Findings", "0", "Hypotheses only", icon_name="target")
            for card in (self.health_card, self.coverage_card, self.observation_card, self.finding_card):
                cards.addWidget(card)
            root.addLayout(cards)

            self.tabs = QTabWidget()
            self.tabs.addTab(self._build_overview_tab(), "Overview and timeline")
            self.tabs.addTab(self._build_events_tab(), "Events")
            self.tabs.addTab(self._build_findings_tab(), "Root-cause hypotheses")
            root.addWidget(self.tabs, 1)

        def _build_overview_tab(self) -> QWidget:
            page = QWidget()
            outer = QVBoxLayout(page)
            outer.setContentsMargins(0, 0, 0, 0)
            scroll = QScrollArea()
            scroll.setObjectName("pageScroll")
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            content = QWidget()
            content.setMinimumHeight(488)
            layout = QVBoxLayout(content)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(8)
            splitter = QSplitter(Qt.Orientation.Vertical)
            splitter.setChildrenCollapsible(False)

            chart_panel = QWidget()
            chart_layout = QVBoxLayout(chart_panel)
            chart_layout.setContentsMargins(0, 0, 0, 0)
            chart_layout.setSpacing(4)
            chart_header = QHBoxLayout()
            chart_title = QLabel("Health by category")
            chart_title.setObjectName("sectionTitle")
            chart_note = QLabel("Missing checks lower coverage and are never treated as passed.")
            chart_note.setObjectName("helperText")
            chart_header.addWidget(chart_title)
            chart_header.addStretch(1)
            chart_header.addWidget(chart_note)
            chart_layout.addLayout(chart_header)
            self.chart = CategoryScoreChart()
            chart_layout.addWidget(self.chart, 1)
            splitter.addWidget(chart_panel)

            timeline_panel = QWidget()
            timeline_layout = QVBoxLayout(timeline_panel)
            timeline_layout.setContentsMargins(0, 0, 0, 0)
            timeline_layout.setSpacing(4)
            timeline_header = QHBoxLayout()
            timeline_title = QLabel("Event timeline")
            timeline_title.setObjectName("sectionTitle")
            timeline_note = QLabel("Click a marker to inspect the event.")
            timeline_note.setObjectName("helperText")
            timeline_header.addWidget(timeline_title)
            timeline_header.addStretch(1)
            timeline_header.addWidget(timeline_note)
            timeline_layout.addLayout(timeline_header)
            self.timeline = TimelineWidget()
            self.timeline.event_selected.connect(self._on_event_selected)
            timeline_layout.addWidget(self.timeline, 1)
            splitter.addWidget(timeline_panel)

            detail_panel = QWidget()
            detail_layout = QVBoxLayout(detail_panel)
            detail_layout.setContentsMargins(0, 0, 0, 0)
            detail_layout.setSpacing(4)
            detail_title = QLabel("Event detail")
            detail_title.setObjectName("sectionTitle")
            detail_layout.addWidget(detail_title)
            self.detail_browser = QTextBrowser()
            self.detail_browser.setMinimumHeight(60)
            self.detail_browser.setHtml(
                styled_html(
                    "<p class=\"muted\">Select an event on the timeline or in the Events tab to see "
                    "its structured evidence.</p>"
                )
            )
            detail_layout.addWidget(self.detail_browser, 1)
            splitter.addWidget(detail_panel)
            splitter.setSizes([208, 136, 104])
            splitter.setStretchFactor(0, 0)
            splitter.setStretchFactor(1, 0)
            splitter.setStretchFactor(2, 1)
            layout.addWidget(splitter, 1)
            scroll.setWidget(content)
            outer.addWidget(scroll)
            return page

        def _build_events_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(8)
            self.event_table = EventTableWidget()
            self.event_table.event_selected.connect(self._on_event_selected)
            layout.addWidget(self.event_table, 1)
            self.event_detail_browser = QTextBrowser()
            self.event_detail_browser.setMaximumHeight(190)
            self.event_detail_browser.setHtml(
                styled_html(
                    "<p class=\"muted\">Select an event row to inspect its details or generate an explanation.</p>"
                )
            )
            layout.addWidget(self.event_detail_browser)
            controls = QHBoxLayout()
            self.explain_event_button = QPushButton("Explain selected event")
            self.explain_event_button.setProperty("variant", "primary")
            self.explain_event_button.setIcon(icon("learn", "#ffffff"))
            self.explain_event_button.setEnabled(False)
            self.explain_event_button.clicked.connect(self._explain_selected_event)
            hint = QLabel("Explanations link the observation to concepts and alternative causes.")
            hint.setObjectName("helperText")
            controls.addWidget(self.explain_event_button)
            controls.addWidget(hint, 1)
            layout.addLayout(controls)
            return page

        def _build_findings_tab(self) -> QWidget:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(8)
            splitter = QSplitter(Qt.Orientation.Horizontal)
            splitter.setChildrenCollapsible(False)
            left = QWidget()
            left_layout = QVBoxLayout(left)
            left_layout.setContentsMargins(0, 0, 0, 0)
            left_layout.setSpacing(4)
            left_title = QLabel("Candidate hypotheses")
            left_title.setObjectName("sectionTitle")
            left_layout.addWidget(left_title)
            self.findings_list = QListWidget()
            self.findings_list.setObjectName("findingsList")
            self.findings_list.currentRowChanged.connect(self._show_finding_detail)
            self.findings_list.itemDoubleClicked.connect(lambda _: self._explain_current_finding())
            left_layout.addWidget(self.findings_list, 1)
            splitter.addWidget(left)

            right = QWidget()
            right_layout = QVBoxLayout(right)
            right_layout.setContentsMargins(0, 0, 0, 0)
            right_layout.setSpacing(4)
            right_title = QLabel("Finding detail")
            right_title.setObjectName("sectionTitle")
            right_layout.addWidget(right_title)
            self.finding_browser = QTextBrowser()
            self.finding_browser.setHtml(
                styled_html(
                    "<p class=\"muted\">No root-cause finding was produced yet. Run a diagnosis or inspect "
                    "observation events and missing checks.</p>"
                )
            )
            right_layout.addWidget(self.finding_browser, 1)
            splitter.addWidget(right)
            splitter.setStretchFactor(0, 1)
            splitter.setStretchFactor(1, 2)
            layout.addWidget(splitter, 1)
            controls = QHBoxLayout()
            self.explain_finding_button = QPushButton("Explain selected finding")
            self.explain_finding_button.setProperty("variant", "primary")
            self.explain_finding_button.setIcon(icon("learn", "#ffffff"))
            self.explain_finding_button.setEnabled(False)
            self.explain_finding_button.clicked.connect(self._explain_current_finding)
            hint = QLabel("Double-click a hypothesis to open its lesson-linked explanation.")
            hint.setObjectName("helperText")
            controls.addWidget(self.explain_finding_button)
            controls.addWidget(hint, 1)
            layout.addLayout(controls)
            return page

        def set_session(self, session: Any) -> None:
            data = session.to_dict() if hasattr(session, "to_dict") else dict(session)
            self._session_data = data
            self._events = list(data.get("events", []))
            self._findings = list(data.get("findings", []))
            self._selected_event = None
            self._selected_finding_index = None
            health = data.get("health_report")
            score = health.get("overall_score") if health else None
            band = health.get("band") if health else None
            provisional = bool(health.get("provisional")) if health else False
            if score is None:
                self.health_card.set_value("Unknown", "Not enough checks completed", tone="neutral")
            else:
                suffix = " · provisional" if provisional else ""
                self.health_card.set_value(
                    f"{float(score):.1f} / 100",
                    f"{band}{suffix}",
                    tone=score_tone(float(score)),
                )
            coverage = health.get("coverage") if health else None
            missing_count = len(data.get("checks_not_analyzed", {}))
            if coverage is None:
                self.coverage_card.set_value("Unknown", "Not analyzed", tone="neutral")
            else:
                coverage_value = float(coverage)
                if missing_count:
                    coverage_detail = f"{missing_count} check(s) not analyzed"
                elif coverage_value < 0.999:
                    coverage_detail = "Partial weighted check coverage"
                else:
                    coverage_detail = "All configured checks analyzed"
                self.coverage_card.set_value(
                    f"{coverage_value * 100:.0f}%",
                    coverage_detail,
                    tone=coverage_tone(coverage_value),
                )
            observations = [event for event in self._events if event.get("nature") == "observation"]
            self.observation_card.set_value(
                str(len(observations)),
                "Recorded facts / measurements",
                tone="info" if observations else "neutral",
            )
            self.finding_card.set_value(
                str(len(self._findings)),
                "Hypotheses requiring evidence",
                tone="warn" if self._findings else "good",
            )
            stream = data.get("stream", {})
            source = stream.get("display_name") or stream.get("source") or ""
            self.summary_label.setText(
                f"Session {data.get('session_id')} · {data.get('state')} · {source}"
            )
            self.export_json_button.setEnabled(True)
            self.export_html_button.setEnabled(True)
            self.chart.set_health_report(health)
            self.event_table.set_events(self._events)
            self.timeline.set_events(self._events)
            self.explain_event_button.setEnabled(False)
            self._selected_event = None
            empty_event = styled_html(
                "<p class=\"muted\">Select an event on the timeline or in the Events tab to see its evidence.</p>"
            )
            self.detail_browser.setHtml(empty_event)
            self.event_detail_browser.setHtml(
                styled_html(
                    "<p class=\"muted\">Select an event row to inspect its details or generate an explanation.</p>"
                )
            )

            self.findings_list.clear()
            for finding in self._findings:
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, finding)
                widget = FindingItemWidget(finding)
                item.setSizeHint(QSize(0, max(66, widget.sizeHint().height())))
                self.findings_list.addItem(item)
                self.findings_list.setItemWidget(item, widget)
            self.explain_finding_button.setEnabled(False)
            if self._findings:
                self.findings_list.setCurrentRow(0)
            else:
                self.finding_browser.setHtml(
                    styled_html(
                        "<p class=\"muted\">No root-cause finding was produced. Inspect observations "
                        "and checks that were not analyzed.</p>"
                    )
                )

        def current_session_id(self) -> str | None:
            value = self._session_data.get("session_id")
            return str(value) if value else None

        def clear_session(self) -> None:
            self._session_data = {}
            self._events = []
            self._findings = []
            self._selected_event = None
            self._selected_finding_index = None
            self.summary_label.setText("Start a diagnosis to inspect evidence, events, and findings.")
            self.health_card.set_value("—", "No complete checks", tone="neutral")
            self.coverage_card.set_value("—", "Not analyzed", tone="neutral")
            self.observation_card.set_value("0", "Recorded facts", tone="neutral")
            self.finding_card.set_value("0", "Hypotheses only", tone="neutral")
            self.chart.set_health_report(None)
            self.event_table.set_events([])
            self.timeline.set_events([])
            self.findings_list.clear()
            self.finding_browser.clear()
            self.detail_browser.clear()
            self.event_detail_browser.clear()
            self.explain_event_button.setEnabled(False)
            self.explain_finding_button.setEnabled(False)
            self.export_json_button.setEnabled(False)
            self.export_html_button.setEnabled(False)

        def _on_event_selected(self, event: dict[str, Any]) -> None:
            self._selected_event = event
            self.explain_event_button.setEnabled(True)
            severity = str(event.get("severity") or "unknown").lower()
            tone = {
                "critical": "bad",
                "error": "bad",
                "warning": "warn",
                "info": "info",
            }.get(severity, "neutral")
            evidence = event.get("evidence") or {}
            evidence_html = (
                kv_table((str(key), value) for key, value in evidence.items())
                if isinstance(evidence, dict) and evidence
                else "<p class=\"muted\">No structured evidence recorded.</p>"
            )
            body = (
                f"<h3>{esc(event.get('code'))}</h3>"
                f"<p>{badge(severity.upper(), tone)} {esc(event.get('description', ''))}</p>"
                + kv_table(
                    (
                        ("Nature", event.get("nature") or "—"),
                        ("Category", event.get("category") or "—"),
                        ("Track / PID", f"{event.get('track') or '—'} / {event.get('pid') if event.get('pid') is not None else '—'}"),
                        ("Event ID", event.get("event_id") or "—"),
                    )
                )
                + "<h3>Recorded evidence</h3>"
                + evidence_html
            )
            html = styled_html(body)
            self.detail_browser.setHtml(html)
            self.event_detail_browser.setHtml(html)

        def _explain_selected_event(self) -> None:
            if self._selected_event is not None:
                self.event_explain_requested.emit(self._selected_event)

        def _show_event_detail(self, event: dict[str, Any]) -> None:
            self._on_event_selected(event)

        def _show_finding_detail(self, row: int) -> None:
            if row < 0 or row >= len(self._findings):
                self._selected_finding_index = None
                self.explain_finding_button.setEnabled(False)
                return
            self._selected_finding_index = row
            self.explain_finding_button.setEnabled(True)
            finding = self._findings[row]
            band = str(finding.get("confidence_band") or "unknown").lower()
            tone = {"high": "good", "medium": "warn", "low": "bad"}.get(band, "neutral")
            confidence = float(finding.get("confidence") or 0.0) * 100.0
            supporting = finding.get("supporting_evidence", [])
            missing = finding.get("missing_evidence", [])
            body = (
                f"<p>{badge(band.upper(), tone)} "
                f"<span class=\"muted\">confidence {confidence:.0f}%</span></p>"
                f"<h3>{esc(finding.get('hypothesis_code'))}</h3>"
                f"<p>{esc(finding.get('hypothesis', ''))}</p>"
                + kv_table((("Fault domain", finding.get("fault_domain") or "—"),))
                + "<h3>Supporting evidence</h3>"
                + bullet_list(supporting, empty="See linked observation IDs.")
                + "<h3>Still missing</h3>"
                + bullet_list(missing)
                + "<h3>Suggested next test</h3>"
                + f"<div class=\"callout\"><p>{esc(finding.get('suggested_next_test') or 'None suggested')}</p></div>"
            )
            self.finding_browser.setHtml(styled_html(body))

        def _explain_current_finding(self) -> None:
            row = self._selected_finding_index
            if row is not None and 0 <= row < len(self._findings):
                self.finding_explain_requested.emit(self._findings[row], list(self._events))
else:

    class AnalysisWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
