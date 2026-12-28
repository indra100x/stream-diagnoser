from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtWidgets import (
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QMessageBox,
        QProgressBar,
        QPushButton,
        QTextBrowser,
        QVBoxLayout,
        QWidget,
    )

    from ui.widgets.capture_role_selector import CaptureRoleSelector
    from ui.workers import CompareWorker

    class ComparisonWindow(QWidget):
        """Two-capture comparison: source/reference versus receiver delivery."""

        def __init__(self, controller: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self.controller = controller
            self._worker: CompareWorker | None = None
            self._report: dict[str, Any] | None = None
            layout = QVBoxLayout(self)
            title = QLabel("Comparative diagnosis")
            title.setObjectName("pageTitle")
            layout.addWidget(title)
            note = QLabel(
                "Compare a source/reference capture with a receiver capture. Alignment quality and "
                "single-vantage limits are shown with the result. Only two capture points are compared in this view."
            )
            note.setWordWrap(True)
            layout.addWidget(note)
            self.source_selector = CaptureRoleSelector("source_reference")
            self.receiver_selector = CaptureRoleSelector("receiver_primary")
            layout.addWidget(self.source_selector)
            layout.addWidget(self.receiver_selector)
            controls = QHBoxLayout()
            self.run_button = QPushButton("Run comparison")
            self.run_button.clicked.connect(self._run)
            self.save_button = QPushButton("Save JSON report…")
            self.save_button.setEnabled(False)
            self.save_button.clicked.connect(self._save_json)
            self.progress = QProgressBar()
            self.progress.setRange(0, 0)
            self.progress.setVisible(False)
            self.status_label = QLabel("Select two saved captures.")
            controls.addWidget(self.run_button)
            controls.addWidget(self.save_button)
            controls.addWidget(self.progress)
            controls.addWidget(self.status_label, 1)
            layout.addLayout(controls)
            self.result_browser = QTextBrowser()
            layout.addWidget(self.result_browser, 1)

        def set_files(self, source_path: str, receiver_path: str) -> None:
            self.source_selector.source_edit.setText(source_path)
            self.receiver_selector.source_edit.setText(receiver_path)

        def _run(self) -> None:
            if self._worker is not None and self._worker.isRunning():
                return
            first_path = self.source_selector.source()
            second_path = self.receiver_selector.source()
            if not first_path or not second_path:
                self._show_error("Choose both a source/reference capture and a receiver capture.")
                return
            for path in (first_path, second_path):
                if not Path(path).expanduser().is_file():
                    self._show_error(f"Capture not found or not a file: {Path(path).name}")
                    return
            # Honor swapped roles if the user assigned them in the opposite rows.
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
            self.progress.setVisible(running)
            self.status_label.setText("Comparing captures…" if running else "")

        def _on_result(self, report: dict[str, Any]) -> None:
            self._report = report
            comparison = report.get("comparison", {})
            alignment = report.get("alignment", {})
            finding = report.get("finding", {})
            guidance = report.get("single_vantage_guidance", {})
            options = "".join(
                f"<li><b>{html.escape(str(item.get('action')))}</b>: {html.escape(str(item.get('description')))}</li>"
                for item in guidance.get("options", [])
            )
            limitations = "".join(
                f"<li>{html.escape(str(item))}</li>" for item in report.get("manifest", {}).get("comparison_limitations", [])
            )
            evidence = "".join(
                f"<li>{html.escape(str(item))}</li>" for item in finding.get("supporting_evidence", [])
            )
            missing = "".join(f"<li>{html.escape(str(item))}</li>" for item in finding.get("missing_evidence", []))
            self.result_browser.setHtml(
                f"<h2>Fault domain: {html.escape(str(comparison.get('fault_domain')))}</h2>"
                f"<p><b>Hypothesis:</b> {html.escape(str(comparison.get('hypothesis')))}</p>"
                f"<p><b>Confidence:</b> {html.escape(str(comparison.get('confidence_band') or 'inconclusive'))} "
                f"({float(comparison.get('confidence') or 0.0) * 100:.0f}%)</p>"
                f"<p><b>Alignment:</b> {html.escape(str(alignment.get('quality')))} "
                f"(confidence {float(alignment.get('confidence') or 0.0):.2f})</p>"
                f"<h3>Supporting evidence</h3><ul>{evidence or '<li>None recorded</li>'}</ul>"
                f"<h3>Missing evidence</h3><ul>{missing or '<li>None recorded</li>'}</ul>"
                f"<h3>What cannot be concluded from this comparison</h3>"
                f"<p>{html.escape(str(guidance.get('limitation', '')))}</p><ul>{limitations}</ul>"
                f"<h3>Recommended next observation points</h3><ul>{options or '<li>None recorded</li>'}</ul>"
            )
            self.status_label.setText(f"Comparison complete: {comparison.get('fault_domain')}")

        def _on_failed(self, message: str) -> None:
            self._show_error(message)

        def _on_finished(self) -> None:
            self._set_running(False)

        def _show_error(self, message: str) -> None:
            self.status_label.setText("Comparison failed")
            QMessageBox.warning(self, "Comparison failed", message)

        def _save_json(self) -> None:
            if self._report is None:
                return
            path, _ = QFileDialog.getSaveFileName(self, "Save comparison report", "comparison.json", "JSON (*.json)")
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
