from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.bootstrap import (
    build_orchestrator,
    classify_source,
    default_database_path,
    default_settings_path,
    prepare_session,
)
from core.comparison.workflow import compare_capture_files
from core.models.session import AnalysisSession
from core.utils.subprocess import CancellationToken
from core.utils.validation import Redactor, ValidationError
from reports.export import build_report, export_session_reports, render_report_html, report_to_json
from storage.database import Database
from storage.repositories import (
    EventRepository,
    FindingRepository,
    SessionRepository,
    SessionSummary,
)
from storage.settings import AppSettings, SettingsStore


class ApplicationController:
    """Qt-independent application facade used by the GUI and tests."""

    def __init__(
        self,
        *,
        database_path: str | Path | None = None,
        settings_store: SettingsStore | None = None,
    ) -> None:
        self.settings_store = settings_store or SettingsStore(default_settings_path())
        self.settings = self.settings_store.load()
        resolved_db = database_path or self.settings.database_path or default_database_path()
        self.database = Database(resolved_db)
        self.database.initialize()
        self.sessions = SessionRepository(self.database)
        self._prune_history(self.settings)
        self.events = EventRepository(self.database)
        self.findings = FindingRepository(self.database)
        self._tokens: dict[str, CancellationToken] = {}
        self._active_steps: dict[str, str] = {}
        self._lock = threading.RLock()
        self._last_sessions: dict[str, AnalysisSession] = {}

    def update_settings(self, settings: AppSettings) -> AppSettings:
        self.settings = settings
        self.settings_store.save(settings)
        self._prune_history(settings)
        return self.settings

    def _prune_history(self, settings: AppSettings) -> None:
        if settings.retention_days <= 0:
            return
        from core.utils.time import utc_now

        self.sessions.prune_older_than(utc_now() - settings.retention_days * 86400.0)

    def create_session(
        self,
        source: str,
        *,
        allow_local: bool | None = None,
        media_enabled: bool | None = None,
        live_capture_seconds: float | None = None,
        session_id: str | None = None,
    ) -> AnalysisSession:
        allow = self.settings.allow_local if allow_local is None else allow_local
        self._validate_source(source, allow_local=allow)
        manager, _, _ = self._engine(media_enabled=media_enabled)
        redacted, info = classify_source(source, allow_local=allow)
        acquisition: dict[str, Any] = {
            "allow_local": bool(allow or info["is_local"]),
            "ffmpeg_path": self.settings.ffmpeg_path,
            "ffprobe_path": self.settings.ffprobe_path,
        }
        if info["mode"] == "live":
            limit = (
                self.settings.live_capture_seconds
                if live_capture_seconds is None
                else live_capture_seconds
            )
            if limit <= 0:
                raise ValidationError("Live capture duration must be positive")
            acquisition["run_seconds"] = float(limit)
        config = {
            "acquisition": acquisition,
            "media": {
                "ffmpeg_path": self.settings.ffmpeg_path,
                "ffprobe_path": self.settings.ffprobe_path,
                "probe_timeout_s": 30.0,
            },
        }
        session = prepare_session(
            manager,
            redacted,
            allow_local=allow or bool(info["is_local"]),
            session_id=session_id,
            config=config,
        )
        return session

    @staticmethod
    def _validate_source(source: str, *, allow_local: bool) -> None:
        classify_source(source, allow_local=allow_local)

    def _engine(self, *, media_enabled: bool | None = None):
        enabled = self.settings.media_enabled if media_enabled is None else bool(media_enabled)
        from core.engine import EventBus, SessionManager

        manager = SessionManager()
        bus = EventBus()
        orchestrator = build_orchestrator(manager, bus, media_enabled=enabled)
        return manager, bus, orchestrator

    @staticmethod
    def _emit_progress(
        callback: Callable[[dict[str, Any]], None] | None,
        payload: dict[str, Any],
    ) -> None:
        if callback is None:
            return
        try:
            callback(payload)
        except Exception:  # noqa: BLE001 - progress reporting must never break analysis
            return

    def run_session(
        self,
        session: AnalysisSession,
        *,
        media_enabled: bool | None = None,
        cancel: CancellationToken | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> AnalysisSession:
        """Run analysis for a prepared session and persist the redacted report.

        Analysis executes on the caller's thread; the GUI runs this method in a
        worker thread so the event loop remains responsive.
        """
        manager, bus, orchestrator = self._engine(media_enabled=media_enabled)
        # Re-use the prepared session object inside a fresh engine's manager.
        manager._sessions[session.session_id] = session
        token = cancel or CancellationToken()
        with self._lock:
            self._tokens[session.session_id] = token

        def forward(payload: dict[str, Any]) -> None:
            if not isinstance(payload, dict):
                return
            kind = payload.get("type")
            if kind == "finished":
                return
            if kind == "step":
                step = str(payload.get("step") or "")
                state = str(payload.get("state") or "")
                with self._lock:
                    if state == "running" and step:
                        self._active_steps[session.session_id] = step
                    elif self._active_steps.get(session.session_id) == step:
                        self._active_steps.pop(session.session_id, None)
            if kind == "plan":
                steps = [str(step) for step in payload.get("steps", [])]
                if "save" not in steps:
                    steps.append("save")
                self._emit_progress(progress_callback, {"type": "plan", "steps": steps})
                return
            self._emit_progress(progress_callback, payload)

        try:
            result = orchestrator.run_session(
                session.session_id,
                cancel=token,
                acquire=True,
                progress_callback=forward,
            )
            analyzed = result.session
            with self._lock:
                self._last_sessions[analyzed.session_id] = analyzed
            self._emit_progress(
                progress_callback,
                {"type": "step", "step": "save", "state": "running"},
            )
            try:
                self.sessions.save_session(analyzed)
            except Exception:
                self._emit_progress(
                    progress_callback,
                    {
                        "type": "step",
                        "step": "save",
                        "state": "failed",
                        "detail": "Could not save the report to local history",
                    },
                )
                raise
            self._emit_progress(
                progress_callback,
                {
                    "type": "step",
                    "step": "save",
                    "state": "completed",
                    "detail": "Saved to local history",
                },
            )
            self._emit_progress(
                progress_callback,
                {"type": "finished", "state": analyzed.state.value},
            )
            return analyzed
        except Exception:
            self._emit_progress(
                progress_callback,
                {"type": "finished", "state": "failed"},
            )
            raise
        finally:
            with self._lock:
                self._tokens.pop(session.session_id, None)
                self._active_steps.pop(session.session_id, None)

    def request_stop(self, session_id: str) -> str:
        """Stop acquisition gracefully when possible, otherwise cancel analysis."""
        with self._lock:
            token = self._tokens.get(session_id)
            active_step = self._active_steps.get(session_id)
        if token is None:
            return "not_running"
        if active_step == "acquire":
            token.stop()
            return "stopping_capture"
        token.cancel()
        return "cancelled"

    def cancel_session(self, session_id: str) -> bool:
        with self._lock:
            token = self._tokens.get(session_id)
        if token is None:
            return False
        token.cancel()
        return True

    def report(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            session = self._last_sessions.get(session_id)
        if session is not None:
            return build_report(session)
        return self.sessions.get_report(session_id)

    def report_html(self, session_id: str) -> str | None:
        report = self.report(session_id)
        return render_report_html(report) if report is not None else None

    def export_session(
        self,
        session_id: str,
        *,
        json_path: str | Path | None = None,
        html_path: str | Path | None = None,
    ) -> dict[str, str]:
        with self._lock:
            session = self._last_sessions.get(session_id)
        if session is None:
            session = self.sessions.get_session(session_id)
        if session is None:
            raise KeyError(f"Unknown session: {session_id}")
        return export_session_reports(session, json_path=json_path, html_path=html_path)

    def history(self, *, query: str | None = None, limit: int = 50) -> list[SessionSummary]:
        return self.sessions.list_sessions(query=query, limit=limit)

    def delete_history(self, session_id: str) -> bool:
        with self._lock:
            self._last_sessions.pop(session_id, None)
        return self.sessions.delete(session_id)

    def session_events(self, session_id: str, *, code: str | None = None, severity: str | None = None) -> list[dict[str, Any]]:
        return self.events.list_events(session_id, code=code, severity=severity)

    def compare_files(
        self,
        source_path: str | Path,
        receiver_path: str | Path,
        *,
        media_enabled: bool | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        enabled = self.settings.media_enabled if media_enabled is None else bool(media_enabled)
        return compare_capture_files(
            source_path,
            receiver_path,
            session_id=session_id,
            media_enabled=enabled,
        )

    def redacted_report_json(self, session_id: str) -> str | None:
        report = self.report(session_id)
        if report is None:
            return None
        return report_to_json(Redactor().mapping(report))

    def close(self) -> None:
        self.database.close()
