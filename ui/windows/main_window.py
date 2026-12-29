from __future__ import annotations

from pathlib import Path
from typing import Any

from core.utils.validation import redact_text
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT


def _app_version() -> str:
    try:
        from importlib.metadata import version

        return version("stream-diagnoser")
    except Exception:  # noqa: BLE001 - version is cosmetic
        return "0.1.0"


if QT_AVAILABLE:
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QAction, QKeySequence
    from PySide6.QtWidgets import (
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QMessageBox,
        QStackedWidget,
        QVBoxLayout,
        QWidget,
    )

    from ui.icons import app_icon, icon
    from ui.theme import STYLESHEET, ensure_app_style
    from ui.windows.analysis_window import AnalysisWindow
    from ui.windows.comparison_window import ComparisonWindow
    from ui.windows.dashboard import DashboardPage
    from ui.windows.history_window import HistoryPage
    from ui.windows.learning_center import LearningCenter
    from ui.windows.lesson_window import LessonWindow
    from ui.windows.settings_window import SettingsWindow
    from ui.workers import AnalysisWorker

    NAV_ITEMS = (
        ("Dashboard", "dashboard"),
        ("Detailed analysis", "analysis"),
        ("Comparative diagnosis", "compare"),
        ("Learning center", "learn"),
        ("History", "history"),
        ("Settings", "settings"),
    )

    class MainWindow(QMainWindow):
        def __init__(
            self,
            controller: Any,
            parent: Any = None,
            *,
            initial_source: str | None = None,
        ) -> None:
            super().__init__(parent)
            ensure_app_style()
            self.controller = controller
            self._worker: AnalysisWorker | None = None
            self._explanation_window: LessonWindow | None = None
            self.setWindowTitle("Stream Diagnoser")
            self.setWindowIcon(app_icon())
            self.resize(1320, 840)
            self.setMinimumSize(1080, 700)
            self.setStyleSheet(STYLESHEET)
            central = QWidget()
            central.setObjectName("appRoot")
            layout = QHBoxLayout(central)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)

            sidebar = QWidget()
            sidebar.setObjectName("sidebar")
            sidebar.setFixedWidth(228)
            sidebar_layout = QVBoxLayout(sidebar)
            sidebar_layout.setContentsMargins(0, 18, 0, 14)
            sidebar_layout.setSpacing(0)

            brand = QWidget()
            brand_layout = QHBoxLayout(brand)
            brand_layout.setContentsMargins(18, 0, 14, 0)
            brand_layout.setSpacing(10)
            brand_mark = QLabel()
            brand_mark.setObjectName("brandMark")
            brand_mark.setFixedSize(34, 34)
            brand_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            brand_mark.setPixmap(app_icon().pixmap(30, 30))
            brand_text = QVBoxLayout()
            brand_text.setSpacing(0)
            brand_title = QLabel("Stream Diagnoser")
            brand_title.setObjectName("brandTitle")
            brand_subtitle = QLabel("Evidence-first diagnostics")
            brand_subtitle.setObjectName("brandSubtitle")
            brand_text.addWidget(brand_title)
            brand_text.addWidget(brand_subtitle)
            brand_layout.addWidget(brand_mark)
            brand_layout.addLayout(brand_text, 1)
            sidebar_layout.addWidget(brand)
            sidebar_layout.addSpacing(18)

            nav_section = QLabel("WORKSPACE")
            nav_section.setObjectName("sidebarSection")
            sidebar_layout.addWidget(nav_section)
            self.nav_list = QListWidget()
            self.nav_list.setObjectName("navList")
            self.nav_list.setIconSize(QSize(18, 18))
            self.nav_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            for label, icon_name in NAV_ITEMS:
                item = QListWidgetItem(label)
                item.setIcon(icon(icon_name, "#cbd5e1"))
                item.setSizeHint(QSize(0, 42))
                self.nav_list.addItem(item)
            sidebar_layout.addWidget(self.nav_list, 1)

            sidebar_footer = QWidget()
            footer_layout = QVBoxLayout(sidebar_footer)
            footer_layout.setContentsMargins(16, 10, 16, 0)
            footer_layout.setSpacing(6)
            local_badge = QLabel("LOCAL WORKSPACE")
            local_badge.setObjectName("sidebarBadge")
            local_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            local_badge.setToolTip("Reports and history stay local; media is never uploaded.")
            version_label = QLabel(f"Version {_app_version()}")
            version_label.setObjectName("sidebarFooter")
            version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            footer_layout.addWidget(local_badge)
            footer_layout.addWidget(version_label)
            sidebar_layout.addWidget(sidebar_footer)
            layout.addWidget(sidebar)

            self.stack = QStackedWidget()
            self.dashboard = DashboardPage()
            self.analysis = AnalysisWindow()
            self.comparison = ComparisonWindow(controller)
            self.learning = LearningCenter()
            self.history = HistoryPage(controller)
            self.settings = SettingsWindow(controller)
            self.dashboard.stream_input.set_live_capture_seconds(
                self.controller.settings.live_capture_seconds
            )
            for page in (
                self.dashboard,
                self.analysis,
                self.comparison,
                self.learning,
                self.history,
                self.settings,
            ):
                self.stack.addWidget(page)
            layout.addWidget(self.stack, 1)
            self.setCentralWidget(central)
            self.statusBar().setSizeGripEnabled(False)

            self.nav_list.currentRowChanged.connect(self._on_page_changed)
            self.nav_list.setCurrentRow(0)
            self.dashboard.start_requested.connect(self._start_analysis)
            self.dashboard.stop_requested.connect(self._stop_analysis)
            self.dashboard.open_analysis_requested.connect(lambda: self._open_page(1))
            self.analysis.finding_explain_requested.connect(self._show_finding_explanation)
            self.analysis.event_explain_requested.connect(self._show_event_explanation)
            self.analysis.export_requested.connect(self._export_analysis)
            self.history.session_selected.connect(self._open_history_session)
            self.settings.settings_saved.connect(self._on_settings_saved)
            self.history.refresh()
            if initial_source:
                self.dashboard.set_source(initial_source)
            self._menu_bar()
            self.statusBar().showMessage("Ready", 4000)

        def _menu_bar(self) -> None:
            file_menu = self.menuBar().addMenu("&File")
            new_action = QAction("New diagnosis", self)
            new_action.setShortcut(QKeySequence("Ctrl+N"))
            new_action.triggered.connect(self._focus_dashboard)
            file_menu.addAction(new_action)
            file_menu.addSeparator()
            exit_action = QAction("E&xit", self)
            exit_action.setShortcut(QKeySequence("Ctrl+Q"))
            exit_action.triggered.connect(self.close)
            file_menu.addAction(exit_action)

            view_menu = self.menuBar().addMenu("&View")
            for index, (label, _) in enumerate(NAV_ITEMS):
                action = QAction(label, self)
                action.setShortcut(QKeySequence(f"Ctrl+{index + 1}"))
                action.triggered.connect(lambda _checked=False, page=index: self._open_page(page))
                view_menu.addAction(action)

            help_menu = self.menuBar().addMenu("&Help")
            learning_action = help_menu.addAction("&Learning center")
            learning_action.triggered.connect(lambda: self._open_page(3))
            about_action = help_menu.addAction("&About")
            about_action.triggered.connect(self._about)

        def _focus_dashboard(self) -> None:
            self._open_page(0)
            self.dashboard.stream_input.source_edit.setFocus()

        def _on_page_changed(self, index: int) -> None:
            self.stack.setCurrentIndex(index)
            if index == 4:
                self.history.refresh()
            elif index == 3:
                self.learning.refresh()

        def _about(self) -> None:
            QMessageBox.information(
                self,
                "Stream Diagnoser",
                f"Stream Diagnoser {_app_version()}\n"
                "Evidence-based stream diagnostics with Learning Mode.\n\n"
                "Diagnoses are evidence-backed hypotheses with explicit uncertainty; "
                "missing checks are not passed checks. Reports and history stay local and redacted.",
            )

        def _open_page(self, index: int) -> None:
            if 0 <= index < self.nav_list.count():
                self.nav_list.setCurrentRow(index)

        def _start_analysis(self) -> None:
            if self._worker is not None and self._worker.isRunning():
                return
            source = self.dashboard.stream_input.source()
            if not source:
                self.dashboard.set_status("Enter a saved capture path or stream URL first.")
                self.dashboard.stream_input.source_edit.setFocus()
                return
            allow_local = self.dashboard.stream_input.allow_local()
            media_enabled = self.dashboard.stream_input.media_enabled()
            live_capture_seconds = self.dashboard.stream_input.live_capture_seconds()
            try:
                session = self.controller.create_session(
                    source,
                    allow_local=allow_local,
                    media_enabled=media_enabled,
                    live_capture_seconds=live_capture_seconds,
                )
            except Exception as exc:  # noqa: BLE001 - show safe validation feedback
                text = redact_text(str(exc))
                self.dashboard.set_status(f"Could not start: {text}")
                QMessageBox.warning(self, "Could not start analysis", text)
                return
            self.dashboard.set_running(True)
            self.statusBar().showMessage("Preparing analysis steps…")
            worker = AnalysisWorker(
                self.controller, session, media_enabled=media_enabled, parent=self
            )
            worker.result_ready.connect(self._on_analysis_ready)
            worker.failed.connect(self._on_analysis_failed)
            worker.progress.connect(self._on_analysis_progress)
            worker.finished.connect(self._on_worker_finished)
            self._worker = worker
            worker.start()

        def _stop_analysis(self) -> None:
            if self._worker is not None and self._worker.isRunning():
                mode = self._worker.request_stop()
                if mode == "stopping_capture":
                    self.dashboard.set_status(
                        "Stopping capture and analyzing the received portion…"
                    )
                else:
                    self.dashboard.set_status("Cancelling after the current safe step…")

        def _on_settings_saved(self, settings: Any) -> None:
            seconds = getattr(settings, "live_capture_seconds", None)
            if seconds is not None:
                self.dashboard.stream_input.set_live_capture_seconds(int(seconds))

        def _on_analysis_progress(self, payload: Any) -> None:
            self.dashboard.update_analysis_progress(payload)
            if not isinstance(payload, dict):
                return
            kind = payload.get("type")
            if kind == "plan":
                steps = payload.get("steps") or []
                self.statusBar().showMessage(f"Analysis: {len(steps)} steps queued")
            elif kind == "step":
                state = str(payload.get("state") or "")
                step = str(payload.get("step") or "")
                label = self.dashboard.progress_panel.label_for(step)
                index = self.dashboard.progress_panel.position_of(step)
                total = self.dashboard.progress_panel.total
                prefix = f"Step {index} of {total}: " if index and total else ""
                if state == "running":
                    self.statusBar().showMessage(f"{prefix}{label}…")
                elif state == "failed":
                    self.statusBar().showMessage(f"Analysis failed at {label}", 8000)
                elif state == "cancelled":
                    self.statusBar().showMessage("Analysis cancelled", 6000)
            elif kind == "finished":
                state = str(payload.get("state") or "")
                if state == "completed":
                    self.statusBar().showMessage("Analysis complete", 6000)
                elif state == "cancelled":
                    self.statusBar().showMessage("Analysis cancelled", 6000)
                elif state == "failed":
                    self.statusBar().showMessage("Analysis failed", 6000)

        def _on_analysis_ready(self, session: Any) -> None:
            state = getattr(session, "state", None)
            state_value = getattr(state, "value", state)
            if state_value:
                if self.dashboard.progress_panel.finished_state != str(state_value):
                    self.dashboard.finish_analysis_progress(str(state_value))
            self.dashboard.show_session(session)
            self.analysis.set_session(session)
            self.history.refresh()
            self._open_page(1)
            short_id = str(getattr(session, "session_id", ""))[:8]
            self.statusBar().showMessage(f"Session {short_id} saved to local history", 8000)

        def _on_analysis_failed(self, message: str) -> None:
            self.dashboard.finish_analysis_progress("failed")
            self.dashboard.set_status(f"Analysis failed: {message}")
            self.statusBar().showMessage("Analysis failed", 6000)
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

        def _show_finding_explanation(
            self, finding: dict[str, Any], events: list[dict[str, Any]]
        ) -> None:
            window = self._explanation_window_instance()
            window.show_finding(finding, events, depth=window.depth())
            window.show()
            window.raise_()
            window.activateWindow()

        def _show_event_explanation(self, event: dict[str, Any]) -> None:
            window = self._explanation_window_instance()
            window.show_event(event, depth=window.depth())
            window.show()
            window.raise_()
            window.activateWindow()

        def _export_analysis(self, kind: str) -> None:
            session_id = self.analysis.current_session_id()
            if not session_id:
                return
            suffix = "json" if kind == "json" else "html"
            path, _ = QFileDialog.getSaveFileName(
                self,
                f"Export {suffix.upper()} report",
                f"{session_id[:8]}.{suffix}",
                "JSON (*.json)" if kind == "json" else "HTML (*.html)",
            )
            if not path:
                return
            try:
                if kind == "json":
                    self.controller.export_session(session_id, json_path=path)
                else:
                    self.controller.export_session(session_id, html_path=path)
            except (KeyError, OSError, ValueError) as exc:
                QMessageBox.warning(self, "Export failed", redact_text(str(exc)))
            else:
                self.statusBar().showMessage(f"Exported {Path(path).name}", 8000)

        def _open_history_session(self, session_id: str) -> None:
            report = self.controller.report(session_id)
            if report is None:
                QMessageBox.warning(
                    self, "Session unavailable", "Stored session report could not be read."
                )
                return
            session_data = report.get("session")
            if not isinstance(session_data, dict):
                QMessageBox.warning(self, "Session unavailable", "Stored session data is incomplete.")
                return
            self.analysis.set_session(session_data)
            self.dashboard.reset_analysis_progress()
            self.dashboard.show_session(session_data)
            self.dashboard.stream_input.set_running(False)
            self._open_page(1)
            self.statusBar().showMessage(f"Opened stored session {session_id[:8]}", 6000)

        def closeEvent(self, event: Any) -> None:
            if self._worker is not None and self._worker.isRunning():
                self._worker.request_cancel()
                if not self._worker.wait(5000):
                    QMessageBox.information(
                        self,
                        "Still stopping",
                        "Analysis is still stopping safely. Try closing again in a moment.",
                    )
                    event.ignore()
                    return
            self.controller.close()
            super().closeEvent(event)
else:

    class MainWindow:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR
