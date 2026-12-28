from __future__ import annotations

import threading
from typing import Any

from core.models.capture_point import CapturePoint, CaptureRole
from core.models.session import AnalysisMode, AnalysisSession
from core.models.stream import Stream
from core.utils.validation import ValidationError, redact_url


class SessionManager:
    """Owns analysis session lifecycle and lookup."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, AnalysisSession] = {}
        self._on_change: list[Any] = []

    def add_listener(self, callback: Any) -> None:
        with self._lock:
            self._on_change.append(callback)

    def _notify(self, session: AnalysisSession) -> None:
        for cb in list(self._on_change):
            try:
                cb(session)
            except Exception:
                continue

    def create_session(
        self,
        *,
        source: str,
        mode: AnalysisMode | str = AnalysisMode.OFFLINE,
        protocol: str = "unknown",
        scheme: str = "",
        is_local: bool = False,
        display_name: str | None = None,
        config: dict[str, Any] | None = None,
        capture_points: list[CapturePoint] | None = None,
        session_id: str | None = None,
    ) -> AnalysisSession:
        if not source or not source.strip():
            raise ValidationError("Session source must not be empty")
        stream = Stream(
            source=redact_url(source.strip()),
            protocol=protocol,
            scheme=scheme,
            is_local=is_local,
            display_name=display_name,
        )
        session = AnalysisSession(stream=stream, mode=AnalysisMode(mode), config=dict(config or {}))
        if session_id:
            session.session_id = session_id
        if capture_points:
            for cp in capture_points:
                if cp.session_id != session.session_id:
                    raise ValidationError("Capture point session_id must match the session")
                session.capture_points.append(cp)
        with self._lock:
            if session.session_id in self._sessions:
                raise ValidationError(f"Session already exists: {session.session_id}")
            self._sessions[session.session_id] = session
        self._notify(session)
        return session

    def attach_capture_point(self, session_id: str, capture_point: CapturePoint) -> None:
        with self._lock:
            session = self._get(session_id)
            if capture_point.session_id != session.session_id:
                raise ValidationError("Capture point session_id must match the session")
            session.capture_points.append(capture_point)
        self._notify(session)

    def get(self, session_id: str) -> AnalysisSession:
        with self._lock:
            return self._get(session_id)

    def _get(self, session_id: str) -> AnalysisSession:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise KeyError(f"Unknown session: {session_id}") from None

    def list_sessions(self) -> list[AnalysisSession]:
        with self._lock:
            return list(self._sessions.values())

    def remove(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def start(self, session_id: str) -> AnalysisSession:
        with self._lock:
            session = self._get(session_id)
            session.start()
        self._notify(session)
        return session

    def complete(self, session_id: str) -> AnalysisSession:
        with self._lock:
            session = self._get(session_id)
            session.complete()
        self._notify(session)
        return session

    def cancel(self, session_id: str, reason: str | None = None) -> AnalysisSession:
        with self._lock:
            session = self._get(session_id)
            session.cancel(reason)
        self._notify(session)
        return session

    def fail(self, session_id: str, error: str) -> AnalysisSession:
        with self._lock:
            session = self._get(session_id)
            session.fail(error)
        self._notify(session)
        return session

    def sync_capture_metadata(self, session_id: str, capture_point: CapturePoint) -> None:
        with self._lock:
            session = self._get(session_id)
            for i, cp in enumerate(session.capture_points):
                if cp.capture_id == capture_point.capture_id:
                    session.capture_points[i] = capture_point
                    break
            else:
                session.capture_points.append(capture_point)
        self._notify(session)

    def default_capture_point(
        self,
        session: AnalysisSession,
        role: CaptureRole = CaptureRole.RECEIVER_PRIMARY,
        capture_method: str = "offline_file",
        artifact_path: str | None = None,
    ) -> CapturePoint:
        return CapturePoint(
            session_id=session.session_id,
            role=role,
            capture_method=capture_method,
            source_identifier=session.stream.source,
            artifact_path=artifact_path,
            protocol=session.stream.protocol,
        )
