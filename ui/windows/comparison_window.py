from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ui.html import badge, bullet_list, esc, kv_table, styled_html
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtWidgets import (
        QFileDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QMessageBox,
        QProgressBar,
        QPushButton,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from ui.icons import icon
    from ui.widgets.capture_role_selector import CaptureRoleSelector
    from ui.workers import CompareWorker

    class ComparisonWindow(QWidget):
        """Two-capture comparison: source/reference versus receiver delivery."""

        def __init__(self, controller: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self.controller = controller
            self._worker: CompareWorker | None = None
            self._report: dict[str, Any] | None = None
            self.setObjectName("page")
            layout = QVBoxLayout(self)
            layout.setContentsMargins(28, 22, 28, 22)
            layout.setSpacing(12)

            title = QLabel("Comparative diagnosis")
            title.setObjectName("pageTitle")
            subtitle = QLabel(
                "Compare a source/reference capture with a receiver capture. Alignment quality and "
                "single-vantage limits are shown with the result."
            )
            subtitle.setObjectName("pageSubtitle")
            subtitle.setWordWrap(True)
            layout.addWidget(title)
            layout.addWidget(subtitle)

            selectors = QHBoxLayout()
            selectors.setSpacing(10)
            left = QVBoxLayout()
            left.setSpacing(4)
            left_label = QLabel("SOURCE / REFERENCE")
            left_label.setObjectName("eyebrow")
            self.source_selector = CaptureRoleSelector("source_reference")
            left.addWidget(left_label)
            left.addWidget(self.source_selector)
            selectors.addLayout(left, 1)
            self.swap_button = QPushButton()
            self.swap_button.setIcon(icon("swap"))
            self.swap_button.setToolTip("Swap source/reference and receiver captures")
            self.swap_button.setProperty("variant", "ghost")
            self.swap_button.setFixedWidth(42)
            self.swap_button.clicked.connect(self._swap)
            selectors.addWidget(self.swap_button, 0)
            right = QVBoxLayout()
            right.setSpacing(4)
            right_label = QLabel("RECEIVER")
            right_label.setObjectName("eyebrow")
            self.receiver_selector = CaptureRoleSelector("receiver_primary")
            right.addWidget(right_label)
            right.addWidget(self.receiver_selector)
            selectors.addLayout(right, 1)
            layout.addLayout(selectors)

            self.error_frame = QFrame()
            self.error_frame.setObjectName("errorBanner")
            error_layout = QHBoxLayout(self.error_frame)
            error_layout.setContentsMargins(12, 8, 12, 8)
            self.error_label = QLabel("")
            self.error_label.setObjectName("errorText")
            self.error_label.setWordWrap(True)
            error_layout.addWidget(self.error_label)
            self.error_frame.setVisible(False)
            layout.addWidget(self.error_frame)

            controls = QHBoxLayout()
            controls.setSpacing(10)
            self.run_button = QPushButton("Run comparison")
            self.run_button.setProperty("variant", "primary")
            self.run_button.setIcon(icon("play", "#ffffff"))
            self.run_button.clicked.connect(self._run)
            self.save_button = QPushButton("Save JSON report…")
            self.save_button.setIcon(icon("save"))
            self.save_button.setEnabled(False)
            self.save_button.clicked.connect(self._save_json)
            self.progress = QProgressBar()
            self.progress.setRange(0, 0)
            self.progress.setFixedWidth(130)
            self.progress.setVisible(False)
            self.status_label = QLabel("Select two saved captures.")
            self.status_label.setObjectName("helperText")
            controls.addWidget(self.run_button)
            controls.addWidget(self.save_button)
            controls.addWidget(self.progress)
            controls.addWidget(self.status_label, 1)
            layout.addLayout(controls)

            self.result_browser = QTextBrowser()
            self.result_browser.setHtml(
                styled_html(
                    "<p class=\"eyebrow\">COMPARISON WORKSPACE</p>"
                    "<h2>Compare source vs receiver</h2>"
                    "<p class=\"muted\">Use two captures from the same stream and overlapping time window "
                    "to narrow where a fault occurs.</p>"
                    "<ul>"
                    "<li>Choose the <b>source / reference</b> capture on the left.</li>"
                    "<li>Choose the <b>receiver</b> capture on the right.</li>"
                    "<li>Run the comparison to inspect alignment quality, evidence, and missing observations.</li>"
                    "</ul>"
                    "<div class=\"callout\"><p><b>Why two vantages?</b> A single capture can show symptoms "
                    "but often cannot tell whether the issue began upstream, in transit, or at the receiver.</p></div>"
                )
            )
            layout.addWidget(self.result_browser, 1)

        def set_files(self, source_path: str, receiver_path: str) -> None:
            self.source_selector.source_edit.setText(source_path)
            self.receiver_selector.source_edit.setText(receiver_path)

        def _swap(self) -> None:
            first_path = self.source_selector.source()
            second_path = self.receiver_selector.source()
            first_host = self.source_selector.host_label()
            second_host = self.receiver_selector.host_label()
            self.source_selector.source_edit.setText(second_path)
            self.receiver_selector.source_edit.setText(first_path)
            self.source_selector.host_edit.setText(second_host)
            self.receiver_selector.host_edit.setText(first_host)
            self.source_selector.set_role("source_reference")
            self.receiver_selector.set_role("receiver_primary")

        def _show_error(self, message: str) -> None:
            self.error_label.setText(message)
            self.error_frame.setVisible(True)
            self.status_label.setText("Comparison failed")

        def _clear_error(self) -> None:
            self.error_frame.setVisible(False)
            self.error_label.setText("")

        def _run(self) -> None:
            if self._worker is not None and self._worker.isRunning():
                return
            self._clear_error()
            first_path = self.source_selector.source()
            second_path = self.receiver_selector.source()
            if not first_path or not second_path:
                self._show_error("Choose both a source/reference capture and a receiver capture.")
                return
            for path in (first_path, second_path):
                if not Path(path).expanduser().is_file():
                    self._show_error(f"Capture not found or not a file: {Path(path).name}")
                    return
            first_is_receiver = self.source_selector.role() in {"receiver_primary", "receiver_secondary"}
            second_is_source = self.receiver_selector.role() in {"source_reference", "local_file_reference"}
            if first_is_receiver and second_is_source:
                first_path, second_path = second_path, first_path
            elif first_is_receiver or second_is_source:
                self._show_error("Assign one source/reference role and one receiver role to the two captures.")
                return
            self._set_running(True)
            self._worker = CompareWorker(
                self.controller,
                str(Path(first_path).expanduser().resolve()),
                str(Path(second_path).expanduser().resolve()),
                parent=self,
            )
            self._worker.result_ready.connect(self._on_result)
            self._worker.failed.connect(self._on_failed)
            self._worker.finished.connect(self._on_finished)
            self._worker.start()

        def _set_running(self, running: bool) -> None:
            self.run_button.setEnabled(not running)
            self.save_button.setEnabled(not running and self._report is not None)
            self.source_selector.setEnabled(not running)
            self.receiver_selector.setEnabled(not running)
            self.swap_button.setEnabled(not running)
            self.progress.setVisible(running)
            if running:
                self.status_label.setText("Comparing captures…")
            elif self.status_label.text() == "Comparing captures…":
                self.status_label.setText("Ready.")

        def _on_result(self, report: dict[str, Any]) -> None:
            self._report = report
            comparison = report.get("comparison", {})
            alignment = report.get("alignment", {})
            finding = report.get("finding", {})
            guidance = report.get("single_vantage_guidance", {})
            domain = str(comparison.get("fault_domain") or "inconclusive").replace("_", " ").strip().capitalize()
            band = str(comparison.get("confidence_band") or "inconclusive").lower()
            tone = {"high": "good", "medium": "warn", "low": "bad"}.get(band, "neutral")
            confidence = float(comparison.get("confidence") or 0.0) * 100.0
            alignment_quality = str(alignment.get("quality") or "unknown").replace("_", " ")
            alignment_confidence = float(alignment.get("confidence") or 0.0)
            options = "".join(
                f"<li><b>{esc(item.get('action'))}</b>: {esc(item.get('description'))}</li>"
                for item in guidance.get("options", [])
            )
            limitations = bullet_list(
                report.get("manifest", {}).get("comparison_limitations", []),
                empty="No additional limitations recorded.",
            )
            evidence = bullet_list(finding.get("supporting_evidence", []))
            missing = bullet_list(finding.get("missing_evidence", []))
            body = (
                f"<p class=\"eyebrow\">COMPARISON RESULT</p>"
                f"<h1>{esc(domain)}</h1>"
                f"<p>{badge(band.upper(), tone)} "
                f"<span class=\"muted\">confidence {confidence:.0f}%</span></p>"
                f"<div class=\"callout\"><p><b>Hypothesis:</b> {esc(comparison.get('hypothesis'))}</p></div>"
                + kv_table(
                    (
                        ("Fault domain", domain),
                        ("Confidence", f"{band} ({confidence:.0f}%)"),
                        ("Alignment", f"{alignment_quality} (confidence {alignment_confidence:.2f})"),
                    )
                )
                + "<h2>Supporting evidence</h2>"
                + evidence
                + "<h2>Missing evidence</h2>"
                + missing
                + "<h2>What cannot be concluded</h2>"
                + f"<div class=\"caution\"><p>{esc(guidance.get('limitation', ''))}</p></div>"
                + limitations
                + "<h2>Recommended next observation points</h2>"
                + (f"<ul>{options}</ul>" if options else "<p class=\"muted\">None recorded.</p>")
            )
            self.result_browser.setHtml(styled_html(body))
            self._clear_error()
            self.status_label.setText(f"Comparison complete · {domain}")
            self.save_button.setEnabled(True)

        def _on_failed(self, message: str) -> None:
            self._show_error(message)

        def _on_finished(self) -> None:
            self._set_running(False)
            if self._worker is not None:
                self._worker.deleteLater()
                self._worker = None

        def _save_json(self) -> None:
            if self._report is None:
                return
            path, _ = QFileDialog.getSaveFileName(
                self, "Save comparison report", "comparison.json", "JSON (*.json)"
            )
            if not path:
                return
            try:
                Path(path).write_text(json.dumps(self._report, indent=2, default=str), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, "Could not save report", str(exc))
            else:
                self.status_label.setText(f"Saved {Path(path).name}")
else:

    class ComparisonWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
