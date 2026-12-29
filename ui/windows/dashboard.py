from __future__ import annotations

from typing import Any

from ui.html import badge, esc, styled_html
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QProgressBar,
        QPushButton,
        QStackedWidget,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from ui.theme import coverage_tone, score_tone, set_tone
    from ui.widgets.analysis_progress import AnalysisProgressPanel
    from ui.widgets.metric_card import MetricCard
    from ui.widgets.stream_input import StreamInputWidget

    class DashboardPage(QWidget):
        start_requested = Signal()
        stop_requested = Signal()
        open_analysis_requested = Signal()

        def __init__(self, parent: Any = None) -> None:
            super().__init__(parent)
            self.setObjectName("page")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(28, 22, 28, 22)
            layout.setSpacing(14)

            hero = QFrame()
            hero.setObjectName("heroCard")
            hero_layout = QVBoxLayout(hero)
            hero_layout.setContentsMargins(24, 20, 24, 20)
            hero_layout.setSpacing(8)
            eyebrow = QLabel("DIAGNOSIS WORKSPACE")
            eyebrow.setObjectName("eyebrow")
            title = QLabel("Diagnose with evidence, not guesses")
            title.setObjectName("heroTitle")
            subtitle = QLabel(
                "Inspect a saved capture or an authorized stream. Facts and hypotheses stay separate, "
                "and missing checks are never counted as passed."
            )
            subtitle.setObjectName("heroSubtitle")
            subtitle.setWordWrap(True)
            hero_layout.addWidget(eyebrow)
            hero_layout.addWidget(title)
            hero_layout.addWidget(subtitle)
            hero_layout.addSpacing(8)
            self.stream_input = StreamInputWidget()
            self.stream_input.start_requested.connect(self.start_requested.emit)
            self.stream_input.stop_requested.connect(self.stop_requested.emit)
            hero_layout.addWidget(self.stream_input)
            layout.addWidget(hero)

            status_frame = QFrame()
            status_frame.setObjectName("statusBar")
            status_layout = QHBoxLayout(status_frame)
            status_layout.setContentsMargins(14, 9, 14, 9)
            status_layout.setSpacing(12)
            self.status_label = QLabel("Ready. Local network URLs are blocked unless explicitly enabled.")
            self.status_label.setWordWrap(True)
            self.progress = QProgressBar()
            self.progress.setRange(0, 0)
            self.progress.setFixedWidth(130)
            self.progress.setVisible(False)
            status_layout.addWidget(self.status_label, 1)
            status_layout.addWidget(self.progress)
            layout.addWidget(status_frame)

            cards = QHBoxLayout()
            cards.setSpacing(12)
            self.health_card = MetricCard(
                "Health", "—", "No diagnosis yet", icon_name="shield"
            )
            self.coverage_card = MetricCard(
                "Coverage", "—", "No checks analyzed", icon_name="coverage"
            )
            self.observation_card = MetricCard(
                "Observations", "0", "Direct facts and measurements", icon_name="list"
            )
            self.finding_card = MetricCard(
                "Hypotheses", "0", "Evidence-backed findings", icon_name="target"
            )
            for card in (self.health_card, self.coverage_card, self.observation_card, self.finding_card):
                cards.addWidget(card)
            layout.addLayout(cards)

            self.lower_stack = QStackedWidget()
            results_page = QWidget()
            lower = QHBoxLayout(results_page)
            lower.setContentsMargins(0, 0, 0, 0)
            lower.setSpacing(14)
            findings_panel = QFrame()
            findings_panel.setObjectName("panelCard")
            findings_layout = QVBoxLayout(findings_panel)
            findings_layout.setContentsMargins(16, 14, 16, 14)
            findings_layout.setSpacing(8)
            findings_header = QHBoxLayout()
            latest_title = QLabel("Latest findings")
            latest_title.setObjectName("panelTitle")
            self.finding_badge = QLabel("No analysis")
            self.finding_badge.setObjectName("pillBadge")
            findings_header.addWidget(latest_title)
            findings_header.addStretch(1)
            findings_header.addWidget(self.finding_badge)
            findings_layout.addLayout(findings_header)
            self.findings_summary = QTextBrowser()
            self.findings_summary.setObjectName("plainBrowser")
            self.findings_summary.setOpenExternalLinks(False)
            self.findings_summary.setHtml(
                styled_html(
                    "<p class=\"muted\">No analysis has run in this session. "
                    "Choose a capture above and run a diagnosis to see findings here.</p>"
                )
            )
            findings_layout.addWidget(self.findings_summary, 1)
            self.open_analysis_button = QPushButton("Open detailed analysis")
            self.open_analysis_button.setObjectName("linkButton")
            self.open_analysis_button.setEnabled(False)
            self.open_analysis_button.clicked.connect(self.open_analysis_requested.emit)
            findings_layout.addWidget(self.open_analysis_button)
            lower.addWidget(findings_panel, 3)

            guide_panel = QFrame()
            guide_panel.setObjectName("panelCard")
            guide_layout = QVBoxLayout(guide_panel)
            guide_layout.setContentsMargins(16, 14, 16, 14)
            guide_layout.setSpacing(8)
            guide_title = QLabel("Reading the result")
            guide_title.setObjectName("panelTitle")
            guide_layout.addWidget(guide_title)
            guide_grid = QGridLayout()
            guide_grid.setContentsMargins(0, 2, 0, 0)
            guide_grid.setHorizontalSpacing(10)
            guide_grid.setVerticalSpacing(8)
            guide_rows = (
                ("Evidence", "Measured facts and observations."),
                ("Hypotheses", "Possible causes and evidence gaps."),
                ("Coverage", "Missing checks never count as passed."),
                ("Privacy", "Local redacted reports; media stays on disk."),
            )
            for row, (key, description) in enumerate(guide_rows):
                key_label = QLabel(key)
                key_label.setObjectName("findingCode")
                key_label.setMinimumWidth(72)
                value_label = QLabel(description)
                value_label.setObjectName("helperText")
                value_label.setWordWrap(True)
                guide_grid.addWidget(
                    key_label, row, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
                )
                guide_grid.addWidget(value_label, row, 1)
                guide_grid.setColumnStretch(1, 1)
            guide_layout.addLayout(guide_grid, 1)
            lower.addWidget(guide_panel, 1)
            self.lower_stack.addWidget(results_page)
            self.progress_panel = AnalysisProgressPanel()
            self.lower_stack.addWidget(self.progress_panel)
            self.lower_stack.setCurrentIndex(0)
            layout.addWidget(self.lower_stack, 1)

            self.status_label.setText("Ready. Local network URLs are blocked unless explicitly enabled.")
            self._has_session = False

        def set_running(self, running: bool) -> None:
            self.stream_input.set_running(running)
            self.progress.setVisible(running)
            if running:
                self.progress_panel.reset()
                self.lower_stack.setCurrentIndex(1)
                self.status_label.setText("Preparing analysis steps…")
            elif self.status_label.text() == "Preparing analysis steps…":
                self.status_label.setText("Ready.")

        def update_analysis_progress(self, payload: Any) -> None:
            if not isinstance(payload, dict):
                return
            kind = payload.get("type")
            if kind == "plan":
                steps = payload.get("steps") or []
                self.progress_panel.set_plan(steps)
                self.lower_stack.setCurrentIndex(1)
                total = self.progress_panel.total
                if total:
                    self.status_label.setText(f"Preparing {total} analysis steps…")
                else:
                    self.status_label.setText("Preparing analysis…")
                return
            if kind == "step":
                step = str(payload.get("step") or "")
                state = str(payload.get("state") or "")
                detail = payload.get("detail")
                if not step or not state:
                    return
                self.progress_panel.update_step(
                    step, state, str(detail) if detail is not None else None
                )
                self.lower_stack.setCurrentIndex(1)
                label = self.progress_panel.label_for(step)
                index = self.progress_panel.position_of(step)
                total = self.progress_panel.total
                prefix = f"Step {index} of {total}: " if index and total else ""
                suffix = {
                    "running": "running",
                    "completed": "done",
                    "skipped": "skipped",
                    "failed": "failed",
                    "cancelled": "cancelled",
                }.get(state)
                if suffix:
                    self.status_label.setText(f"{prefix}{label} — {suffix}")
                return
            if kind == "finished":
                self.finish_analysis_progress(str(payload.get("state") or ""))

        def finish_analysis_progress(self, state: str) -> None:
            self.progress_panel.set_finished(state)
            total = self.progress_panel.total
            if state == "completed":
                if total:
                    self.status_label.setText(f"Analysis complete: all {total} steps finished.")
                else:
                    self.status_label.setText("Analysis complete.")
            elif state == "cancelled":
                self.status_label.setText("Analysis cancelled before completion.")
            elif state == "failed":
                self.status_label.setText("Analysis failed before completion.")

        def reset_analysis_progress(self) -> None:
            self.progress_panel.reset()
            self.lower_stack.setCurrentIndex(0)

        def set_status(self, text: str) -> None:
            self.status_label.setText(text)

        def set_source(self, source: str) -> None:
            self.stream_input.set_source(source)
            self.status_label.setText("Capture selected. Choose Start diagnosis to analyze it.")

        def show_session(self, session: Any) -> None:
            data = session.to_dict() if hasattr(session, "to_dict") else dict(session)
            self._has_session = True
            health = data.get("health_report")
            if health and health.get("overall_score") is not None:
                score = float(health["overall_score"])
                provisional = " · provisional" if health.get("provisional") else ""
                self.health_card.set_value(
                    f"{score:.1f} / 100",
                    f"{health.get('band')}{provisional}",
                    tone=score_tone(score),
                )
                coverage = float(health.get("coverage", 0.0))
                missing = len(data.get("checks_not_analyzed", {}))
                if missing:
                    coverage_detail = f"{missing} check(s) not analyzed"
                elif coverage < 0.999:
                    coverage_detail = "Partial weighted check coverage"
                else:
                    coverage_detail = "All configured checks analyzed"
                self.coverage_card.set_value(
                    f"{coverage * 100:.0f}%",
                    coverage_detail,
                    tone=coverage_tone(coverage),
                )
            else:
                self.health_card.set_value("Unknown", "Not enough checks completed", tone="neutral")
                self.coverage_card.set_value("Unknown", "Not analyzed", tone="neutral")
            events = data.get("events", [])
            observations = [event for event in events if event.get("nature") == "observation"]
            findings = data.get("findings", [])
            self.observation_card.set_value(
                str(len(observations)),
                "Recorded facts / measurements",
                tone="info" if observations else "neutral",
            )
            self.finding_card.set_value(
                str(len(findings)),
                "Hypotheses, not facts",
                tone="warn" if findings else "good",
            )
            if findings:
                rows = []
                for item in findings[:5]:
                    band = str(item.get("confidence_band") or "unknown").lower()
                    tone = {"high": "good", "medium": "warn", "low": "bad"}.get(band, "neutral")
                    rows.append(
                        "<tr>"
                        f"<td>{badge(band.upper(), tone)}</td>"
                        f"<td><b>{esc(item.get('hypothesis_code'))}</b><br>"
                        f"<span class=\"muted\">{esc(item.get('hypothesis', ''))}</span></td>"
                        "</tr>"
                    )
                if len(findings) > 5:
                    rows.append(
                        f"<tr><td colspan=\"2\" class=\"muted\">+ {len(findings) - 5} more in Detailed analysis</td></tr>"
                    )
                body = "<table>" + "".join(rows) + "</table>"
                self.finding_badge.setText(f"{len(findings)} finding(s)")
                set_tone(self.finding_badge, "warn")
            else:
                body = (
                    "<p class=\"muted\">No root-cause finding was produced. Open Detailed analysis "
                    "to inspect observations and checks that were not analyzed.</p>"
                )
                self.finding_badge.setText("No findings")
                set_tone(self.finding_badge, "good")
            self.findings_summary.setHtml(styled_html(body))
            self.open_analysis_button.setEnabled(True)
            stream = data.get("stream", {})
            source_name = stream.get("display_name") or stream.get("source") or "Unknown source"
            self.status_label.setText(
                f"Session {str(data.get('session_id', ''))[:8]} · {data.get('state', 'unknown')} · {source_name}"
            )
            if str(data.get("state", "")) == "completed" or not self.progress_panel.steps:
                self.lower_stack.setCurrentIndex(0)
else:

    class DashboardPage:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
