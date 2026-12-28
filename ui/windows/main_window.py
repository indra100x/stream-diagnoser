from __future__ import annotations

from typing import Any

from app.application import ApplicationController
from core.utils.validation import redact_text
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtWidgets import (
        QHBoxLayout,
        QListWidget,
        QMainWindow,
        QMessageBox,
        QStackedWidget,
        QWidget,
    )

    from ui.theme import STYLESHEET
    from ui.windows.analysis_window import AnalysisWindow
    from ui.windows.comparison_window import ComparisonWindow
    from ui.windows.dashboard import DashboardPage
    from ui.windows.history_window import HistoryPage
    from ui.windows.learning_center import LearningCenter
    from ui.windows.lesson_window import LessonWindow
    from ui.windows.settings_window import SettingsWindow
    from ui.workers import AnalysisWorker

    class MainWindow(QMainWindow):
        def __init__(
            self,
            controller: ApplicationController,
            parent: Any = None,
            *,
            initial_source: str | None = None,
        ) -> None:
            super().__init__(parent)
            self.controller = controller
            self._worker: AnalysisWorker | None = None
            self._explanation_window: LessonWindow | None = None
            self.setWindowTitle("Stream Diagnoser")
            self.resize(1220, 780)
            self.setStyleSheet(STYLESHEET)
            central = QWidget()
            layout = QHBoxLayout(central)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            self.nav_list = QListWidget()
            self.nav_list.setObjectName("navList")
            self.nav_list.setFixedWidth(180)
            for label in ("Dashboard", "Detailed analysis", "Comparative diagnosis", "Learning center", "History", "Settings"):
                self.nav_list.addItem(label)
            layout.addWidget(self.nav_list)
            self.stack = QStackedWidget()
            self.dashboard = DashboardPage()
            self.analysis = AnalysisWindow()
            self.comparison = ComparisonWindow(controller)
            self.learning = LearningCenter()
            self.history = HistoryPage(controller)
            self.settings = SettingsWindow(controller)
            for page in (self.dashboard, self.analysis, self.comparison, self.learning, self.history, self.settings):
                self.stack.addWidget(page)
            layout.addWidget(self.stack, 1)
            self.setCentralWidget(central)
            self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
            self.nav_list.setCurrentRow(0)
            self.dashboard.start_requested.connect(self._start_analysis)
            self.dashboard.stop_requested.connect(self._stop_analysis)
            self.analysis.finding_explain_requested.connect(self._show_finding_explanation)
            self.analysis.event_explain_requested.connect(self._show_event_explanation)
            self.history.session_selected.connect(self._open_history_session)
            self.history.refresh()
            if initial_source:
                self.dashboard.set_source(initial_source)
            self._menu_bar()

        def _menu_bar(self) -> None:
            file_menu = self.menuBar().addMenu("&File")
            exit_action = file_menu.addAction("E&xit")
            exit_action.triggered.connect(self.close)
            help_menu = self.menuBar().addMenu("&Help")
            learning_action = help_menu.addAction("&Learning center")
            learning_action.triggered.connect(lambda: self._open_page(3))
            about_action = help_menu.addAction("&About")
            about_action.triggered.connect(self._about)

        def _about(self) -> None:
            QMessageBox.information(
                self,
                "Stream Diagnoser",
                "Stream Diagnoser\nEvidence-based stream diagnostics with Learning Mode.\n"
                "Diagnoses are evidence-backed hypotheses with explicit uncertainty; "
                "missing checks are not passed checks.",
            )

        def _open_page(self, index: int) -> None:
            self.nav_list.setCurrentRow(index)

        def _start_analysis(self) -> None:
            if self._worker is not None and self._worker.isRunning():
                return
            source = self.dashboard.stream_input.source()
            if not source:
                self.dashboard.set_status("Enter a saved capture path or stream URL first.")
                return
            allow_local = self.dashboard.stream_input.allow_local()
            media_enabled = self.dashboard.stream_input.media_enabled()
            try:
                session = self.controller.create_session(
                    source,
                    allow_local=allow_local,
                    media_enabled=media_enabled,
                )
            except Exception as exc:  # noqa: BLE001 - show safe validation feedback
                text = redact_text(str(exc))
                self.dashboard.set_status(f"Could not start: {text}")
                QMessageBox.warning(self, "Could not start analysis", text)
                return
            self.dashboard.set_running(True)
            self.dashboard.set_status("Analysis running in background…")
            worker = AnalysisWorker(self.controller, session, media_enabled=media_enabled, parent=self)
            worker.result_ready.connect(self._on_analysis_ready)
            worker.failed.connect(self._on_analysis_failed)
            worker.finished.connect(self._on_worker_finished)
            self._worker = worker
            worker.start()

        def _stop_analysis(self) -> None:
            if self._worker is not None and self._worker.isRunning():
                self._worker.request_cancel()
                self.dashboard.set_status("Cancelling after the current safe step…")

        def _on_analysis_ready(self, session: Any) -> None:
            self.dashboard.show_session(session)
            self.analysis.set_session(session)
            self.history.refresh()
            self._open_page(1)
            self.statusBar().showMessage(f"Session saved: {session.session_id}", 8000)

        def _on_analysis_failed(self, message: str) -> None:
            self.dashboard.set_status(f"Analysis failed: {message}")
            QMessageBox.warning(self, "Analysis failed", message)

        def _on_worker_finished(self) -> None:
            self.dashboard.set_running(False)
            if self._worker is not None:
                self._worker.deleteLater()
                self._worker = None

        def _explanation_window_instance(self) -> LessonWindow:
            if self._explanation_window is None:
                self._explanation_window = LessonWindow(self)
            return self._explanation_window

        def _show_finding_explanation(self, finding: dict[str, Any], events: list[dict[str, Any]]) -> None:
            window = self._explanation_window_instance()
            window.show_finding(finding, events, depth=window.depth())
            window.show()

        def _show_event_explanation(self, event: dict[str, Any]) -> None:
            window = self._explanation_window_instance()
            window.show_event(event, depth=window.depth())
            window.show()

        def _open_history_session(self, session_id: str) -> None:
            report = self.controller.report(session_id)
            if report is None:
                QMessageBox.warning(self, "Session unavailable", "Stored session report could not be read.")
                return
            session_data = report.get("session")
            if not isinstance(session_data, dict):
                QMessageBox.warning(self, "Session unavailable", "Stored session data is incomplete.")
                return
            self.analysis.set_session(session_data)
            self.dashboard.show_session(session_data)
            self.dashboard.stream_input.set_running(False)
            self._open_page(1)

        def closeEvent(self, event: Any) -> None:
            if self._worker is not None and self._worker.isRunning():
                self._worker.request_cancel()
                self._worker.wait(3000)
            self.controller.close()
            super().closeEvent(event)
else:

    class MainWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
