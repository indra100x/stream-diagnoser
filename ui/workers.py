from __future__ import annotations

from typing import Any

from app.application import ApplicationController
from core.models.session import AnalysisSession
from core.utils.validation import redact_text
from ui.qt_compat import QT_AVAILABLE, QT_IMPORT_ERROR, QT_INSTALL_HINT

if QT_AVAILABLE:
    from PySide6.QtCore import QThread, Signal

    class AnalysisWorker(QThread):
        """Runs one analysis off the UI thread so the window stays responsive."""

        result_ready = Signal(object)
        failed = Signal(str)
        progress = Signal(object)

        def __init__(
            self,
            controller: ApplicationController,
            session: AnalysisSession,
            *,
            media_enabled: bool | None = None,
            parent: Any = None,
        ) -> None:
            super().__init__(parent)
            self.controller = controller
            self.session = session
            self.media_enabled = media_enabled

        def _forward_progress(self, payload: Any) -> None:
            self.progress.emit(payload)

        def run(self) -> None:
            try:
                analyzed = self.controller.run_session(
                    self.session,
                    media_enabled=self.media_enabled,
                    progress_callback=self._forward_progress,
                )
            except Exception as exc:  # noqa: BLE001 - boundary reports sanitized errors
                self.failed.emit(redact_text(str(exc)))
            else:
                self.result_ready.emit(analyzed)

        def request_stop(self) -> str:
            return self.controller.request_stop(self.session.session_id)

        def request_cancel(self) -> None:
            self.controller.cancel_session(self.session.session_id)

    class CompareWorker(QThread):
        result_ready = Signal(object)
        failed = Signal(str)

        def __init__(
            self,
            controller: ApplicationController,
            source_path: str,
            receiver_path: str,
            *,
            media_enabled: bool | None = None,
            parent: Any = None,
        ) -> None:
            super().__init__(parent)
            self.controller = controller
            self.source_path = source_path
            self.receiver_path = receiver_path
            self.media_enabled = media_enabled

        def run(self) -> None:
            try:
                report = self.controller.compare_files(
                    self.source_path,
                    self.receiver_path,
                    media_enabled=self.media_enabled,
                )
            except Exception as exc:  # noqa: BLE001 - boundary reports sanitized errors
                self.failed.emit(redact_text(str(exc)))
            else:
                self.result_ready.emit(report)
else:

    class _UnavailableWorker:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError(f"{QT_INSTALL_HINT} ({QT_IMPORT_ERROR})") from QT_IMPORT_ERROR

    class AnalysisWorker(_UnavailableWorker):  # type: ignore[no-redef]
        pass

    class CompareWorker(_UnavailableWorker):  # type: ignore[no-redef]
        pass
